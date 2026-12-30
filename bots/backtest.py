"""Test på fortiden. Beslutning ved lukketid, handel til næste dags åbningskurs."""
import json
from datetime import datetime

import numpy as np

import fred
import learn
from book import START, Book
from data import DATA, D, lists
from strategies import BOTS, ETFS, SECTOR

FIRST = "2019-01-02"


def simulate(d, bot, p, a):
    book, mem, target, curve = Book(), {}, None, []
    trades = wins = 0
    gross = []
    night = bot.id == "nat"
    for i in range(a, len(d.dates)):
        need = set(book.pos) | set(target or {})
        op = {s: float(d.O[i, d.ix[s]]) if d.traded[i, d.ix[s]] else float(d.C[i, d.ix[s]]) for s in need}
        done = []
        if night:
            if book.pos:
                done = book.rebalance({}, op, ETFS, d.dates[i])
            cl = {"SPY": float(d.C[i, d.ix["SPY"]])}
            book.rebalance(bot.decide(d, i, p, mem, False), cl, ETFS, d.dates[i])
        else:
            if i > a and target is not None:
                done = book.rebalance(target, op, ETFS, d.dates[i])
            dead = [s for s in book.pos if not d.live(i, s)]
            target = bot.decide(d, i, p, mem, i == a)
            if dead and target is None:     # forsvundet fra børsen: lukkes til sidste kurs
                eq = book.equity({s: float(d.C[i, d.ix[s]]) for s in book.pos})
                target = {s: v["qty"] * float(d.C[i, d.ix[s]]) / eq for s, v in book.pos.items() if s not in dead}
        px = {s: float(d.C[i, d.ix[s]]) for s in book.pos}
        book.interest(px, 365 / 252)
        for t in done:
            if t.get("closed"):
                trades += 1
                wins += t["ret"] > 0
        curve.append(book.equity(px))
        gross.append(book.gross(px) / curve[-1] if curve[-1] > 0 else 0)
    return np.array(curve), {"trades": trades, "winrate": wins / trades if trades else None, "gross": float(np.mean(gross))}


def stats(v):
    v = np.concatenate([[START], v])
    r = np.diff(v) / v[:-1]
    return {"total": v[-1] / v[0] - 1, "cagr": (v[-1] / v[0]) ** (252 / len(r)) - 1, "maxdd": float((v / np.maximum.accumulate(v) - 1).min()),
            "sharpe": float(r.mean() / r.std() * 252 ** 0.5) if r.std() else 0.0}


def learned(d, rets, a):
    """Skifter version undervejs, når beviset er stærkt nok. Starter med standarden."""
    now, out, switches = 0, [], []
    for k in range(rets.shape[1]):
        out.append(rets[now, k])
        if d.month_end(a + k):
            new = learn.pick(rets, now, k + 1)
            if new != now:
                switches.append([d.dates[a + k], now, new])
                now = new
    return np.array(out), now, switches


def main():
    from alpaca import Alpaca
    api = Alpaca("ALPACA_A_KEY", "ALPACA_A_SECRET")     # kun til at hente kurser
    pool = lists(api, 2017, datetime.now().year)
    names = sorted(set(ETFS) | set(SECTOR) | {s for y, v in pool.items() if int(y) >= 2019 for s in v})
    ahead = api.calendar(30)
    d = D(api.daily_bars(names, "2016-01-04"), pool, {k: fred.fetch(k) for k in fred.LAG}, ahead)
    result = run(d)
    (DATA / "backtest.json").write_text(json.dumps(result["public"], ensure_ascii=False, default=float))
    (DATA / "versions.json").write_text(json.dumps(result["versions"], ensure_ascii=False, indent=1, default=float))


def run(d):
    a = next(i for i, x in enumerate(d.dates) if x >= FIRST)
    dates = d.dates[a:]
    spy = d.C[a:, d.ix["SPY"]]
    spy = START * spy / d.O[a, d.ix["SPY"]]
    print(len(d.names), "aktier og fonde,", dates[0], "til", dates[-1], flush=True)
    pub = {"from": dates[0], "to": dates[-1], "dates": dates[::10] + [dates[-1]], "curves": {}, "stats": {}, "years": {}}
    ver = {"date": dates[-1], "bots": {}}

    def years(v):
        out, prev = {}, START
        for x, e in zip(dates, v):
            out[x[:4]] = e
        for y in out:
            out[y], prev = out[y] / prev - 1, out[y]
        return {y: round(float(r), 4) for y, r in out.items()}
    for k, bot in BOTS.items():
        curves, info = zip(*(simulate(d, bot, p, a) for p in bot.versions))
        rets = np.array([np.diff(np.concatenate([[START], c])) / np.concatenate([[START], c])[:-1] for c in curves])
        r, now, sw = learned(d, rets, a)
        v = START * np.cumprod(1 + r)
        S = {**stats(v), **info[now], "plain": stats(curves[0])["total"], "switches": sw}
        pub["stats"][k], pub["years"][k] = S, years(v)
        pub["curves"][k] = [round(float(x)) for x in [*v[::10], v[-1]]]
        ver["bots"][k] = {"now": now, "switches": sw, "compare": learn.compare(rets, now, rets.shape[1])}
        versions = ["%.0f%%" % (100 * stats(c)["total"]) for c in curves]
        print(f"{bot.name:18s} {S['total']:8.1%} pr. år {S['cagr']:6.1%} fald {S['maxdd']:6.1%} sharpe {S['sharpe']:.2f} investeret {S['gross']:.0%} handler {S['trades']}"
              f" | versioner {versions} skift {len(sw)}", flush=True)
    pub["stats"]["SPY"], pub["years"]["SPY"] = stats(spy), years(spy)
    pub["curves"]["SPY"] = [round(float(x)) for x in [*spy[::10], spy[-1]]]
    print("S&P 500", {k: round(float(x), 3) for k, x in pub["stats"]["SPY"].items()})
    return {"public": pub, "versions": ver}


if __name__ == "__main__":
    main()
