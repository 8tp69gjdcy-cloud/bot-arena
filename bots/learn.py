"""Læring. Botten lærer af tre ting, og kun af det, der allerede er sket:

1. Alle opskrifter fra de sidste to år (skyggehandler): hvad skete der, når signalerne kom?
   Et signal dømmes kun, når beviset er stærkt. Ellers jager botten tilfældigheder.
2. Egne handler, som tæller tredobbelt.
3. Egne tab: en aktie, den har tabt på to gange i træk, får karantæne.

Resultatet måles i R: 1 R er det beløb, der blev sat på spil. +2 R betyder, at gevinsten var det dobbelte.
"""
import re

import numpy as np

from indicators import real
from strategies import find

WINDOW = 504        # handelsdage, der læres af
SHRINK = 25         # så mange neutrale handler lægges oveni, så få heldige træffere ikke styrer
MIN_N = 40          # mindst så mange tilfælde, før et signal kan dømmes
PROOF = 2.0         # beviskrav (t-værdi): under det regnes forskellen for tilfældig
OWN = 3             # egne handler tæller tredobbelt
QUARANTINE = 40     # handelsdages karantæne til en aktie efter to tab i træk


def key(sig):
    """Samler signaler med tal i under ét navn. Short-signaler har deres egne navne og læres for sig."""
    if sig.startswith("ADX"):
        return "ADX over 20 i nedtrend" if "nedtrend" in sig else "ADX over 20"
    if sig.startswith("volumen"):
        return "høj volumen i faldet" if sig.endswith("i faldet") else "høj volumen"
    if sig.startswith("RSI(14)"):
        return "RSI(14) over 60" if "oppe" in sig else "RSI(14) under 40"
    for a, b in (("RSI(2) var oversolgt", "RSI(2) oversolgt"), ("RSI(2) var overkøbt", "RSI(2) overkøbt"),
                 ("støtte", "støtte testet før"), ("modstand testet", "modstand testet før")):
        if sig.startswith(a):
            return b
    if re.match(r"RSI \d", sig):
        return "RSI 25-50" if "svaghed" in sig else "RSI 50-75"
    return sig


def result_r(s, entry, stop, out, atr):
    """Gevinst i R med rigtige kurser. entry, stop og out er i grafens egne tal (spejlet for short)."""
    a, b, c = (real(s, v) for v in (entry, max(min(stop, entry - 0.25 * atr), entry * 0.05), out))
    return (c - a) / (a - b)


def shadows(bot, ind, levels, warmup, member=None):
    """Følger hver opskrift til dørs med bottens egne salgsregler, én ad gangen pr. aktie.
    member(s, dato): var aktien på listen den dag? Returnerer (skyggehandler, {dato: [(s, signal)]})."""
    out, found = [], {}
    for s, x in ind.items():
        n, busy = len(x["c"]), -1
        for i in np.flatnonzero(bot.maybe(x)):
            i = int(i)
            if i < warmup or (member and not member(s, x["d"][i])):
                continue
            e = find(bot, s, x, i)
            if not e:
                continue
            found.setdefault(x["d"][i], []).append((s, e))
            if i <= busy or i + 1 >= n:
                continue
            px = float(x["o"][i + 1])
            pos = {"entry": px, "stop": e["stop"], "days": 0}
            j = i + 1
            while j < n:
                pos["days"] += 1
                bot.update(x, j, pos)
                if bot.exit(x, j, pos):
                    break
                j += 1
            if j + 1 >= n:      # ikke afsluttet endnu: intet at lære
                busy = n
                continue
            busy = j
            out.append({"s": s, "in": x["d"][i], "out": x["d"][j + 1], "level": levels.get(x["d"][i], {}).get("level", "medvind"),
                        "side": "short" if s[0] == "-" else "long", "keys": [key(k) for k in e["signals"]],
                        "r": result_r(s, px, e["stop"], float(x["o"][j + 1]), float(x["atr"][i]))})
    out.sort(key=lambda t: t["out"])
    return out, found


class Side:
    """Det, botten ved om sine køb (long) eller sine væddemål på fald (short)."""

    def __init__(self, rows, level, short):
        self.level, self.n = level, len(rows)
        tot = sum(w for *_, w in rows)
        self.base = sum(r * w for _, r, _, w in rows) / tot if tot else 0.0
        acc, lev = {}, {}
        for ks, r, lv, w in rows:
            lev.setdefault(lv, []).append(r)
            for k in set(ks):
                acc.setdefault(k, []).append((r, w, lv))
        self.sig = {}
        for k, v in acc.items():
            n, w = len(v), sum(x[1] for x in v)
            raw = sum(r * q for r, q, _ in v) / w
            sd = (sum(q * (r - raw) ** 2 for r, q, _ in v) / w) ** 0.5
            t = (raw - self.base) / (sd / n ** 0.5) if sd and n > 1 else 0.0
            est = (raw * w + SHRINK * self.base) / (w + SHRINK)     # trukket mod bottens gennemsnit
            proven = n >= MIN_N and abs(t) >= PROOF
            self.sig[k] = {"n": n, "win": sum(r > 0 for r, *_ in v) / n, "r": est, "t": t,
                           "weight": 1.0 if not proven else 0.0 if t < 0 and est < 0 else 0.5 if t < 0 else 1.5}
        # Har botten selv klaret sig dårligere i det vejr, vi har nu? Ellers behøver den ikke bremse.
        now = lev.get(level, [])
        self.level_n, self.level_r = len(now), (sum(now) + SHRINK * self.base) / (len(now) + SHRINK)
        self.brake = bool(level != "medvind" and not (len(now) >= MIN_N and self.level_r >= self.base))
        # Køb holder pause, hvis de har tabt i snit de sidste to år. Short skal omvendt først have tjent penge:
        # aktier stiger over tid, så et væddemål på fald starter i modvind.
        self.ok = bool(self.n >= MIN_N and self.base > 0 if short else not (self.n >= MIN_N and self.base < 0))


class Brain:
    """Alt, botten ved på en bestemt dag."""

    def __init__(self, shadow, own, today, since, level):
        rows = {"long": [], "short": []}
        for t in shadow:
            if since <= t["out"] <= today:
                rows[t["side"]].append((t["keys"], t["r"], t["level"], 1))
        for t in own:
            if t["out"] <= today and t.get("r") is not None:
                rows[t.get("side", "long")].append(([key(k) for k in t["signals"]], t["r"], t.get("level", level), OWN))
        self.level, self.side = level, {k: Side(v, level, k == "short") for k, v in rows.items()}
        self.sig = {**self.side["long"].sig, **self.side["short"].sig}

    def weight(self, sig):
        return self.sig.get(key(sig), {"weight": 1.0})["weight"]


def quarantine(own, days):
    """Aktier, botten skal holde sig fra: {symbol: (dage tilbage, antal tab i træk)}."""
    out, at, streak = {}, {d: i for i, d in enumerate(days)}, {}
    for t in own:
        streak[t["symbol"]] = streak.get(t["symbol"], 0) + 1 if t["ret"] < 0 else 0
        out.pop(t["symbol"], None)
        k = streak[t["symbol"]]
        if k >= 2:
            # dagen kan mangle, hvis handlen er fra i dag
            left = QUARANTINE - (len(days) - 1 - at.get(t["out"], len(days) - 1))
            if left > 0:
                out[t["symbol"]] = (left, k)
    return out

