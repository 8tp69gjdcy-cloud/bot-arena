"""Et regnskab på 10.000 USD. Samme kode bruges i testen og i de rigtige kørsler."""
import math

START = 10_000.0
LOAN = 0.0625           # årlig rente på lånte penge (Alpacas sats)
SMALL = 0.02            # ændringer under 2 % af formuen er ikke en handel værd
ETF_COST, STOCK_COST = 0.0002, 0.0007   # spread og glidning pr. handel


class Book:
    def __init__(self, cash=START, pos=None):
        self.cash, self.pos = cash, pos or {}     # pos: {symbol: {"qty", "avg", ...}}, minus-antal er en short

    def equity(self, px):
        return self.cash + sum(p["qty"] * px[s] for s, p in self.pos.items())

    def gross(self, px):
        return sum(abs(p["qty"]) * px[s] for s, p in self.pos.items())

    def interest(self, px, days=1):
        """Rente på den del af købene, der er lånt til."""
        debt = max(0.0, sum(p["qty"] * px[s] for s, p in self.pos.items() if p["qty"] > 0) - max(self.equity(px), 0))
        self.cash -= debt * LOAN / 365 * days

    def rebalance(self, target, px, etfs, day, mark=None):
        """Handler hen mod målet {symbol: andel af formuen}. Returnerer handlerne."""
        eq, done = self.equity(px), []
        if eq <= 0:
            target = {}
        order = sorted(set(self.pos) | set(target), key=lambda s: target.get(s, 0) - self.pos.get(s, {"qty": 0})["qty"] * px.get(s, 0) / max(eq, 1))
        for s in order:     # salg først, så køb
            p = px.get(s)
            if not p or p != p:
                continue
            have = self.pos.get(s, {"qty": 0.0})["qty"]
            want = target.get(s, 0.0) * eq / p
            if want < 0:
                want = -math.floor(-want)      # shorts kan kun handles i hele aktier
            diff = want - have
            if not diff or (want and have and want * have > 0 and abs(diff) * p < SMALL * eq):
                continue
            fill = p * (1 + math.copysign(ETF_COST if s in etfs else STOCK_COST, diff))
            self.cash -= diff * fill
            t = {"s": s, "qty": round(diff, 4), "px": round(fill, 2)}
            old = self.pos.get(s)
            if old and have * diff < 0:         # lukker helt eller delvist: gør gevinsten op
                part = min(abs(diff), abs(have))
                t["pnl"] = round(math.copysign(part, have) * (fill - old["avg"]), 2)
                t["ret"] = round(math.copysign(1, have) * (fill / old["avg"] - 1), 4)
            if want == 0:
                t["closed"] = True
                self.pos.pop(s)
            elif not old or have * want < 0:
                self.pos[s] = {"qty": want, "avg": fill, "since": day}
            else:
                if abs(want) > abs(have):
                    old["avg"] = (have * old["avg"] + diff * fill) / want
                old["qty"] = want
            if s in self.pos and mark and s in mark:
                self.pos[s]["mark"] = mark[s]
            done.append(t)
        return done
