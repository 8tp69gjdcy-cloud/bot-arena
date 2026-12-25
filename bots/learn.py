"""Læring. Botten lærer af tre ting, og kun af det, der allerede er sket:

1. Alle opskrifter fra de sidste to år (skyggehandler): hvad skete der, når signalerne kom?
   Resultatet regnes for sig i medvind, blandet og modvind.
2. Egne handler, som tæller tredobbelt.
3. Egne tab: aktier, den tabte på, får karantæne, og efter en dårlig stime sættes risikoen ned.

Resultatet måles i R: 1 R er det beløb, der blev sat på spil. +2 R betyder, at gevinsten var det dobbelte.
"""
import re

WINDOW = 504        # handelsdage, der læres af
SHRINK = 25         # så mange neutrale handler lægges oveni, så få heldige træffere ikke styrer
MIN_N = 20          # mindst så mange tilfælde, før et signal kan sættes på pause
OWN = 3             # egne handler tæller tredobbelt
QUARANTINE = 10     # handelsdage efter ét tab i en aktie
QUARANTINE_2 = 60   # efter to tab i træk
STREAK = 12         # egne handler, der kigges på ved risiko


def key(sig):
    for a, b in (("ADX", "ADX over 20"), ("volumen", "høj volumen"), ("RSI(14)", "RSI(14) under 40"),
                 ("RSI(2)", "RSI(2) oversolgt"), ("støtte", "støtte testet før")):
        if sig.startswith(a):
            return b
    return "RSI 50-75" if re.match(r"RSI \d", sig) else sig


def shadows(bot, ind, levels, warmup):
    """Følger hver opskrift til dørs med bottens egne salgsregler, én ad gangen pr. aktie."""
    out, entries = [], {}
    for s, x in ind.items():
        n, busy = len(x["c"]), -1
        ent = entries[s] = {}
        for i in range(warmup, n):
            e = bot.entry(x, i)
            if not e:
                continue
            ent[i] = e
            if i <= busy or i + 1 >= n:
                continue
            px = float(x["o"][i + 1])
            pos = {"entry": px, "stop": e["stop"], "days": 0}
            risk = max(px - e["stop"], 0.25 * float(x["atr"][i]))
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
                        "keys": [key(k) for k in e["signals"]], "r": (float(x["o"][j + 1]) - px) / risk})
    out.sort(key=lambda t: t["out"])
    return out, entries


class Brain:
    """Det, botten ved på en bestemt dag."""

    def __init__(self, shadow, own, today, since, level):
        rows = [(t["keys"], t["r"], t["level"], 1) for t in shadow if since <= t["out"] <= today]
        rows += [([key(k) for k in t["signals"]], t["r"], t.get("level", level), OWN) for t in own if t["out"] <= today and t.get("r") is not None]
        self.level, self.n = level, len(rows)
        tot = sum(w for *_, w in rows)
        self.base = sum(r * w for _, r, _, w in rows) / tot if tot else 0.0
        acc = {}
        for ks, r, lv, w in rows:
            for k in set(ks):
                a = acc.setdefault(k, {"n": 0, "sum": 0.0, "w": 0, "ln": 0, "lsum": 0.0, "lw": 0, "win": 0})
                a["n"] += 1; a["w"] += w; a["sum"] += r * w; a["win"] += r > 0
                if lv == level:
                    a["ln"] += 1; a["lw"] += w; a["lsum"] += r * w
        self.sig = {}
        for k, a in acc.items():
            allm = (a["sum"] + SHRINK * self.base) / (a["w"] + SHRINK)      # trukket mod bottens gennemsnit
            est = (a["lsum"] + SHRINK * allm) / (a["lw"] + SHRINK)           # og derefter mod dagens vejr
            paused = a["n"] >= MIN_N and est < -0.05
            self.sig[k] = {"n": a["n"], "n_level": a["ln"], "win": a["win"] / a["n"], "r": est,
                           "weight": 0.0 if paused else min(2.0, max(0.25, 1 + 4 * (est - self.base)))}

    def weight(self, sig):
        return self.sig.get(key(sig), {"weight": 1.0})["weight"]

    def expect(self, signals):
        v = [self.sig[key(k)]["r"] for k in signals if key(k) in self.sig]
        return sum(v) / len(v) if v else self.base


def quarantine(own, days):
    """Aktier, botten skal holde sig fra: {symbol: (dage tilbage, antal tab i træk)}."""
    out, at, streak = {}, {d: i for i, d in enumerate(days)}, {}
    for t in own:
        streak[t["symbol"]] = streak.get(t["symbol"], 0) + 1 if t["ret"] < 0 else 0
        out.pop(t["symbol"], None)
        k = streak[t["symbol"]]
        if k:
            # dagen kan mangle, hvis handlen er fra i dag
            left = (QUARANTINE_2 if k >= 2 else QUARANTINE) - (len(days) - 1 - at.get(t["out"], len(days) - 1))
            if left > 0:
                out[t["symbol"]] = (left, k)
    return out


def humility(own):
    """Halv til fuld risiko ud fra de seneste egne handler."""
    r = [t["r"] for t in own[-STREAK:] if t.get("r") is not None]
    return 0.6 if len(r) >= 6 and sum(r) / len(r) < -0.1 else 1.0
