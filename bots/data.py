"""Alle grafer i tabeller: en række pr. halve time (eller dag), en kolonne pr. aktie.

Bot-reglen: ved række t må kun rækker til og med t bruges, og kun dagskurser til og med dagen før."""
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from strategies import ETFS, SECTOR

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
NY, UTC = ZoneInfo("America/New_York"), ZoneInfo("UTC")
STEP = timedelta(minutes=30)
HISTORY = 25                        # handelsdage med halvtimesgrafer, før botterne må begynde
MIN_PRICE, MIN_TURN = 5, 20e6       # aktien skal koste mindst 5 USD og omsætte for 20 mio. USD om dagen


def bar_times(sessions):
    """[(starttid i UTC som tekst, dag, nummer på dagen)] for alle halve timer i åbningstiden."""
    out = []
    for k, s in enumerate(sessions):
        a, b = (datetime.fromisoformat(f"{s['date']}T{s[x]}").replace(tzinfo=NY) for x in ("open", "close"))
        n = 0
        while a < b:
            out.append((a.astimezone(UTC).strftime("%Y-%m-%dT%H:%M"), k, n))
            a, n = a + STEP, n + 1
    return out


def liquid(C, V):
    """[dage x aktier]: hvilke aktier der er nemme at handle, set ved lukketid den dag."""
    T = np.nan_to_num(C * V)
    cs = np.vstack([np.zeros((1, T.shape[1])), np.cumsum(T, axis=0, dtype=float)])
    turn = np.zeros_like(T)
    turn[19:] = (cs[20:] - cs[:-20]) / 20
    old = np.zeros(T.shape, bool)
    old[70:] = np.isfinite(C[:-70])
    with np.errstate(invalid="ignore"):
        return (turn >= MIN_TURN) & (C >= MIN_PRICE) & old


def fill(C):
    """Uden handel gælder den sidste kurs."""
    C = C.copy()
    for i in range(1, len(C)):
        gap = np.isnan(C[i])
        C[i, gap] = C[i - 1, gap]
    return C


class Charts:
    def __init__(self, names, sessions, first, daily, bars):
        """sessions: alle handelsdage, også de næste uger. first: nummeret på den første dag med halvtimesgrafer.
        daily: (C, V) med en række pr. session. bars: (O, C, V) med en række pr. halve time fra dagen first."""
        self.names, self.ix = names, {s: k for k, s in enumerate(names)}
        self.sessions = [s["date"] for s in sessions]
        times = [x for x in bar_times(sessions) if x[1] >= first]
        O, C, V = bars
        n = len(C)
        self.count = {}
        for _, d, _ in times:
            self.count[d] = self.count.get(d, 0) + 1
        self.times = [x[0] for x in times[:n]]
        self.day = np.array([x[1] for x in times[:n]])
        self.slot = np.array([x[2] for x in times[:n]])
        self.at = {(d, s): t for t, (d, s) in enumerate(zip(self.day.tolist(), self.slot.tolist()))}
        self.C, self.O, self.V = fill(C), O, np.nan_to_num(V)
        self.DC, self.DV = fill(daily[0]), daily[1]
        self.stock = np.array([s not in ETFS for s in names])
        self.liq = liquid(*daily) & self.stock
        with np.errstate(invalid="ignore", divide="ignore"):
            self.R = np.vstack([np.full((1, len(names)), np.nan, np.float32), self.C[1:] / self.C[:-1] - 1])
            self.DR = np.vstack([np.full((1, len(names)), np.nan, np.float32), self.DC[1:] / self.DC[:-1] - 1])
            self.cumV, pv = self.V.copy(), np.nan_to_num(self.C) * self.V
            self.open = np.where(np.isfinite(O), O, self.C)
            for t in range(1, n):
                if self.slot[t]:
                    self.cumV[t] += self.cumV[t - 1]
                    pv[t] += pv[t - 1]
                    o = self.open[t - 1]
                    self.open[t] = np.where(np.isfinite(o), o, self.open[t])
            self.vwap = np.where(self.cumV > 0, pv / self.cumV, self.C)

    def left(self, t):
        """Halve timer tilbage af dagen efter række t."""
        return self.count[int(self.day[t])] - 1 - int(self.slot[t])

    def ok(self, t):
        """Aktier, der er nemme at handle, bedømt på dagene før."""
        return self.liq[self.day[t] - 1] & np.isfinite(self.C[t])

    def px(self, t, s):
        return float(self.C[t, self.ix[s]])

    def ret(self, t, s, n):
        return float(self.C[t, self.ix[s]] / self.C[t - n, self.ix[s]] - 1)

    def mean(self, t, s, n):
        return float(np.mean(self.C[t - n + 1:t + 1, self.ix[s]]))

    def before(self, t):
        """Lukkekursen dagen før, for alle aktier."""
        return self.C[t - int(self.slot[t]) - 1]

    def same_time(self, t, n, ahead=0):
        """Rækkerne for samme klokkeslæt de sidste n dage."""
        d, s = int(self.day[t]), int(self.slot[t]) + ahead
        return [self.at[d - k, s] for k in range(1, n + 1) if (d - k, s) in self.at]


def live_names(names, C, V, keep=()):
    """Kolonnerne, der er værd at hente halvtimesgrafer for."""
    ever = liquid(C, V).any(axis=0)
    must = set(ETFS) | set(SECTOR) | set(keep)
    return [k for k, s in enumerate(names) if ever[k] or s in must]
