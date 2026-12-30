"""Alle kurser i tabeller: en række pr. handelsdag, en kolonne pr. aktie."""
import json
from pathlib import Path

import numpy as np

import fred
import scan
from strategies import ETFS, SECTOR

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
WARM = 252 + 10     # dage, før alle strategier er klar


class D:
    def __init__(self, bars, lists, series, ahead=()):
        """ahead: de næste handelsdage, så botterne ved, hvornår måneden slutter."""
        self.dates = bars["SPY"]["d"]
        self.all = list(self.dates) + list(ahead)
        n, row = len(self.dates), {d: i for i, d in enumerate(self.dates)}
        self.names = [s for s, b in bars.items() if len(b["d"]) > 30]
        self.ix = {s: k for k, s in enumerate(self.names)}
        self.O, self.C, self.V = (np.full((n, len(self.names)), np.nan) for _ in range(3))
        for k, s in enumerate(self.names):
            r = np.array([row.get(d, -1) for d in bars[s]["d"]])
            ok = r >= 0
            for M, q in ((self.O, "o"), (self.C, "c"), (self.V, "v")):
                M[r[ok], k] = np.asarray(bars[s][q], float)[ok]
        self.traded = np.isfinite(self.C)
        for i in range(1, n):       # en dag uden handel beholder gårsdagens kurs
            gap = ~self.traded[i]
            self.C[i, gap] = self.C[i - 1, gap]
        with np.errstate(invalid="ignore", divide="ignore"):
            self.R = np.vstack([np.full(len(self.names), np.nan), self.C[1:] / self.C[:-1] - 1])
        sets = {y: set(v) | set(SECTOR) for y, v in lists.items()}
        self.mask = {y: np.array([s in v and s not in ETFS for s in self.names]) for y, v in sets.items()}
        self.fred = {k: fred.Series(k, v) for k, v in series.items()}
        self.months, self._mr = {}, {}
        for i, d in enumerate(self.all):
            self.months.setdefault(d[:7], []).append(i)

    def date(self, i):
        return self.all[i]

    def month_end(self, i):
        return self.all[i][:7] != self.all[i + 1][:7]

    def day_no(self, i):
        """Handelsdag nummer i måneden, 1 er den første."""
        return i - self.months[self.all[i][:7]][0] + 1

    def days_left(self, i):
        """Handelsdage tilbage i måneden efter dag i."""
        return self.months[self.all[i][:7]][-1] - i

    def live(self, i, s):
        k = self.ix.get(s)
        return k is not None and self.traded[max(0, i - 4):i + 1, k].any()

    def member(self, i):
        """Aktier på listen det år, som også blev handlet i dag og har et års kurser."""
        return self.mask[self.all[i][:4]] & self.traded[i] & np.isfinite(self.C[i - 252])

    def vol(self, i, n):
        return self.R[i - n + 1:i + 1].std(axis=0)

    def month_ret(self, y, m):
        k = f"{y}-{m:02d}"
        if k not in self._mr:
            r = self.months.get(k)
            self._mr[k] = self.C[r[-1]] / self.C[r[0] - 1] - 1 if r and r[0] > 0 and r[-1] < len(self.dates) else None
        return self._mr[k]


def lists(api, first, last):
    """De mest handlede aktier, som de så ud ved hvert års start. Gemmes, da fortiden ikke ændrer sig."""
    f = DATA / "pool.json"
    known = json.loads(f.read_text()) if f.exists() else {}
    names = None
    for y in range(first, last + 1):
        if str(y) not in known:
            names = names or scan.stocks(api)
            known[str(y)] = scan.top(api, names, f"{y - 1}-12-20")
            print("Liste for", y, "fundet blandt", len(names), "aktier", flush=True)
    f.write_text(json.dumps(known))
    return known
