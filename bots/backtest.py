"""Test på det sidste år. Beslutning efter hver halve time, handel til den næste halve times første kurs."""
import json

import numpy as np

import learn
import scan
from book import START, Book
from data import DATA, HISTORY, Charts, bar_times, liquid, live_names
from strategies import BOTS, ETFS, SECTOR

DAYS, WARM = 250, 260       # dage i testen, og dage med dagskurser før den


def simulate(G, bot, p, a):
    book, mem, target, curve = Book(), {}, None, []
    trades = wins = orders = 0
    gross = []
    n = len(G.C)
    price = lambda M, t, s: float(M[t, G.ix[s]])
    for t in range(a, n):
        if target is not None:
            need = set(book.pos) | set(target)
            op = {s: price(G.O, t, s) if np.isfinite(G.O[t, G.ix[s]]) else price(G.C, t, s) for s in need}
            for x in book.rebalance(target, op, ETFS, ""):
                orders += 1
                if x.get("closed"):
                    trades += 1
                    wins += x["ret"] > 0
        target = bot.decide(G, t, p, mem)
        if t + 1 == n or G.left(t) == 0:
            px = {s: price(G.C, t, s) for s in book.pos}
            book.interest(px, 365 / 252)
            curve.append(book.equity(px))
            gross.append(book.gross(px) / curve[-1] if curve[-1] > 0 else 0)
    return np.array(curve), {"trades": trades, "orders": orders / len(curve), "winrate": wins / trades if trades else None, "gross": float(np.mean(gross))}


def stats(v):
    v = np.concatenate([[START], v])
    r = np.diff(v) / v[:-1]
    return {"total": v[-1] / v[0] - 1, "cagr": (v[-1] / v[0]) ** (252 / len(r)) - 1, "maxdd": float((v / np.maximum.accumulate(v) - 1).min()),
            "sharpe": float(r.mean() / r.std() * 252 ** 0.5) if r.std() else 0.0}


def learned(dates, rets):
    """Skifter version undervejs, når beviset er stærkt nok. Starter med standarden."""
    now, out, switches = 0, [], []
    for k in range(rets.shape[1]):
        out.append(rets[now, k])
        if k % 5 == 4:
            new = learn.pick(rets, now, k + 1)
            if new != now:
                switches.append([dates[k], now, new])
                now = new
    return np.array(out), now, switches


def load(api):
    """Henter alt: først dagskurser for hele markedet, så halvtimesgrafer for dem, der har været nemme at handle."""
    sessions = api.calendar(800, 40)
    from datetime import datetime
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    last = max(k for k, s in enumerate(sessions) if s["date"] < today)
    cut = last - DAYS - HISTORY - WARM + 1
    sessions, last = sessions[cut:], last - cut
    names = sorted(set(ETFS) | set(SECTOR) | set(scan.stocks(api, gone=True)))
    _, C, V = api.daily(names, [s["date"] for s in sessions[:last + 1]])
    use = live_names(names, C, V)
    names, C, V = [names[k] for k in use], C[:, use], V[:, use]
    first = WARM
    keys = [x[0] for x in bar_times(sessions[:last + 1]) if x[1] >= first]
    good, must = liquid(C, V), np.array([s in ETFS or s in SECTOR for s in names])
    want = {sessions[k]["date"]: [names[i] for i in np.flatnonzero(must | good[k - 22:k + 23].any(axis=0))] for k in range(first, last + 1)}
    print(f"{len(names)} aktier og fonde, {np.mean([len(x) for x in want.values()]):.0f} om dagen. Henter grafer", flush=True)
    return Charts(names, sessions, first, (C, V), api.half_hours(names, keys, want))


def main():
    from alpaca import Alpaca
    result = run(load(Alpaca("ALPACA_A_KEY", "ALPACA_A_SECRET")))     # kun til at hente kurser
    (DATA / "backtest.json").write_text(json.dumps(result["public"], ensure_ascii=False, default=float))
    (DATA / "versions.json").write_text(json.dumps(result["versions"], ensure_ascii=False, indent=1, default=float))


def run(G):
    a = G.at[int(G.day[0]) + HISTORY, 0]
    dates = [G.sessions[k] for k in sorted(set(G.day[a:].tolist()))]
    ends = [t for t in range(a, len(G.C)) if t + 1 == len(G.C) or G.left(t) == 0]
    spy = START * G.C[ends, G.ix["SPY"]].astype(float) / float(G.O[a, G.ix["SPY"]])
    print(dates[0], "til", dates[-1], "| nemme at handle på sidste dag:", int(G.ok(len(G.C) - 1).sum()), flush=True)
    pub = {"from": dates[0], "to": dates[-1], "dates": dates[::3] + [dates[-1]], "curves": {}, "stats": {}}
    ver = {"date": dates[-1], "bots": {}}
    for k, bot in BOTS.items():
        curves, info = zip(*(simulate(G, bot, p, a) for p in bot.versions))
        rets = np.array([np.diff(np.concatenate([[START], c])) / np.concatenate([[START], c])[:-1] for c in curves])
        r, now, sw = learned(dates, rets)
        v = START * np.cumprod(1 + r)
        S = {**stats(v), **info[now], "plain": stats(curves[0])["total"], "switches": sw}
        pub["stats"][k] = S
        pub["curves"][k] = [round(float(x)) for x in [*v[::3], v[-1]]]
        ver["bots"][k] = {"now": now, "switches": sw, "compare": learn.compare(rets, now, rets.shape[1])}
        print(f"{bot.name:18s} {S['total']:8.1%} fald {S['maxdd']:6.1%} sharpe {S['sharpe']:.2f} investeret {S['gross']:.0%}"
              f" | versioner {['%.0f%%' % (100 * stats(c)['total']) for c in curves]} handler om dagen {['%.1f' % i['orders'] for i in info]} skift {len(sw)}", flush=True)
    pub["stats"]["SPY"] = stats(spy)
    pub["curves"]["SPY"] = [round(float(x)) for x in [*spy[::3], spy[-1]]]
    print("S&P 500", {k: round(float(x), 3) for k, x in pub["stats"]["SPY"].items()})
    return {"public": pub, "versions": ver}


if __name__ == "__main__":
    main()
