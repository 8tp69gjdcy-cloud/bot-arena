"""Økonomiske tal fra FRED, den amerikanske centralbanks database."""
import csv
import io
import time

import numpy as np
import requests

# dage, før tallet var offentligt kendt (så testen ikke kender fremtiden)
LAG = {"VIXCLS": 1, "T10Y3M": 1, "UNRATE": 40, "CPIAUCSL": 45, "ICSA": 6}


def fetch(series, start="2014-01-01"):
    for attempt in range(5):
        try:
            r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": series, "cosd": start}, timeout=30)
            r.raise_for_status()
            out = [(d, float(v)) for d, v in list(csv.reader(io.StringIO(r.text)))[1:] if v not in ("", ".")]
            if out:
                return out
        except (requests.RequestException, ValueError) as e:
            print(f"FRED {series}: {e}")
        time.sleep(2 ** attempt)
    return []


class Series:
    """at(dato) giver alle værdier, der var kendt den dag."""

    def __init__(self, name, rows):
        self.known = np.array([d for d, _ in rows], "datetime64[D]") + np.timedelta64(LAG[name], "D")
        self.v = np.array([v for _, v in rows], float)

    def at(self, day):
        return self.v[:np.searchsorted(self.known, np.datetime64(day), side="right")]
