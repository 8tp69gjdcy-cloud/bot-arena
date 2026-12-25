"""Makro: er der medvind eller modvind i økonomien? Syv ja/nej-tjek hver dag.

Makro vælger aldrig aktier. Den bestemmer kun, hvor meget der må investeres.
Markedsdata kommer fra Alpaca (ETF'er), økonomiske tal fra FRED (den amerikanske centralbanks database).
"""
import csv
import io
import time

import numpy as np
import requests

import indicators as ta

ETFS = ["SPY", "HYG", "IEF", "XLK", "XLF", "XLV", "XLE", "XLP", "XLY", "XLI", "XLC"]
SECTOR = {s: e for e, l in {
    "XLK": "AAPL MSFT NVDA AVGO AMD CRM ORCL CSCO INTC QCOM TXN ADBE IBM", "XLF": "JPM V MA BAC GS MS",
    "XLV": "UNH JNJ MRK PFE ABT LLY", "XLE": "XOM CVX COP", "XLP": "PG COST KO PEP WMT TGT",
    "XLY": "AMZN TSLA HD LOW MCD NKE SBUX", "XLI": "GE CAT BA HON UPS", "XLC": "GOOGL META NFLX DIS"}.items() for s in l.split()}
# dage, før tallet var offentligt kendt (så testen ikke snyder)
FRED = {"VIXCLS": 1, "DGS10": 1, "UNRATE": 40, "CPIAUCSL": 45}
# cap: højst så meget i køb (af formuen). size: hvor stort hvert køb er. Gælder ikke short.
LEVELS = {"medvind": {"cap": 9, "size": 1.0}, "blandet": {"cap": 9, "size": 0.85}, "modvind": {"cap": 0.60, "size": 0.6}}


def fred(series, start="2014-01-01"):
    for attempt in range(4):
        try:
            r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": series, "cosd": start}, timeout=30)
            r.raise_for_status()
            rows = list(csv.reader(io.StringIO(r.text)))[1:]
            out = [(d, float(v)) for d, v in rows if v not in ("", ".")]
            if out:
                return out
        except (requests.RequestException, ValueError) as e:
            print(f"FRED {series}: {e}")
        time.sleep(2 ** attempt)
    return []


def align(series, dates, lag):
    """Seneste kendte værdi (og dens nummer i rækken) for hver dato, med forsinkelse."""
    if not series:
        return [None] * len(dates)
    known = (np.array([d for d, _ in series], "datetime64[D]") + np.timedelta64(lag, "D"))
    pos = np.searchsorted(known, np.array(dates, "datetime64[D]"), side="right") - 1
    return [int(p) if p >= 0 else None for p in pos]


def compute(etf, ind, fr):
    """{dato: {"level", "score", "checks": [{"name", "ok", "text"}]}} for hver SPY-dag."""
    spy = etf["SPY"]
    dates = spy["d"]
    ratio = {}
    if "HYG" in etf and "IEF" in etf:
        hy, ie = (dict(zip(etf[k]["d"], etf[k]["c"])) for k in ("HYG", "IEF"))
        r = np.array([hy[d] / ie[d] if d in hy and d in ie else np.nan for d in dates])
        ratio = r, ta.sma(np.where(np.isnan(r), np.nanmean(r), r), 50)
    above, total = {}, {}
    for x in ind.values():
        for d, c, m in zip(x["d"], x["c"], x["sma200"]):
            if m == m:
                total[d] = total.get(d, 0) + 1
                above[d] = above.get(d, 0) + (c > m)
    at = {k: align(fr.get(k), dates, lag) for k, lag in FRED.items()}
    val = {k: [v for _, v in fr.get(k) or []] for k in FRED}
    num = lambda v, n=1: f"{v:.{n}f}".replace(".", ",")
    out = {}
    for i, d in enumerate(dates):
        ch = []
        add = lambda name, ok, text: ch.append({"name": name, "ok": bool(ok), "text": text})
        if spy["sma200"][i] == spy["sma200"][i]:
            add("Markedets trend", spy["c"][i] > spy["sma200"][i], f"S&P 500 er {num(100 * (spy['c'][i] / spy['sma200'][i] - 1))} % fra 200-dages snit")
        if total.get(d):
            p = above[d] / total[d]
            add("Bredde", p > .5, f"{100 * p:.0f} % af de 50 aktier er over 200-dages snit")
        if ratio and i >= 50 and ratio[0][i] == ratio[0][i]:
            add("Kredit", ratio[0][i] > ratio[1][i], "risikable obligationer klarer sig " + ("bedre" if ratio[0][i] > ratio[1][i] else "dårligere") + " end sikre")
        p = at["VIXCLS"][i]
        if p is not None:
            add("Frygt (VIX)", val["VIXCLS"][p] < 22, f"VIX er {num(val['VIXCLS'][p])}, grænsen er 22")
        p = at["DGS10"][i]
        if p is not None and p >= 60:
            ch10 = val["DGS10"][p] - val["DGS10"][p - 60]
            add("Renter", ch10 < .5, f"10-årig rente er {num(val['DGS10'][p], 2)} %, ændret {num(ch10, 2)} point på 3 måneder")
        p = at["UNRATE"][i]
        if p is not None and p >= 14:
            u = val["UNRATE"]
            m3 = lambda q: sum(u[q - 2:q + 1]) / 3
            rise = m3(p) - min(m3(q) for q in range(p - 12, p))
            add("Arbejdsløshed", rise < .5, f"{num(u[p])} %, {num(max(rise, 0))} point over årets laveste niveau")
        p = at["CPIAUCSL"][i]
        if p is not None and p >= 18:
            c = val["CPIAUCSL"]
            y = lambda q: 100 * (c[q] / c[q - 12] - 1)
            add("Inflation", y(p) < y(p - 6) + .3, f"{num(y(p))} % om året mod {num(y(p - 6))} % et halvt år før")
        s = sum(k["ok"] for k in ch) / len(ch) if ch else 1
        out[d] = {"level": "medvind" if s >= .7 else "blandet" if s >= .4 else "modvind", "score": f"{sum(k['ok'] for k in ch)} af {len(ch)}", "checks": ch}
    return out


def tag_sectors(ind, etf):
    """Markerer dage, hvor aktiens sektor klarer sig bedre end S&P 500 (over 50-dages snit)."""
    spy = dict(zip(etf["SPY"]["d"], etf["SPY"]["c"]))
    good = {}
    for e in set(SECTOR.values()) & set(etf):
        x = etf[e]
        r = np.array([c / spy[d] if d in spy else np.nan for d, c in zip(x["d"], x["c"])])
        good[e] = dict(zip(x["d"], r > ta.sma(np.where(np.isnan(r), 1, r), 50)))
    for s, x in ind.items():
        g = good.get(SECTOR.get(s), {})
        x["sector"] = np.array([bool(g.get(d)) for d in x["d"]])
