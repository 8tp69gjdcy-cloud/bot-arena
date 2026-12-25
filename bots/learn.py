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
MIN_N = 40          # mindst så mange tilfælde, før et signal kan dømmes
PROOF = 2.0         # beviskrav (t-værdi): under det regnes forskellen for tilfældig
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
        self.brake = level != "medvind" and not (len(now) >= MIN_N and self.level_r >= self.base)

    def weight(self, sig):
        return self.sig.get(key(sig), {"weight": 1.0})["weight"]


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
