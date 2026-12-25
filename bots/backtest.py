"""Backtest: samme regler som live. Signal ved lukketid, handel til næste dags
åbningskurs, og 0,05 % i omkostning pr. handel (spread og glidning)."""
import json
from pathlib import Path

import numpy as np

import indicators as ta
import learn
import macro
from engine import RULES, decide
from strategies import BOTS, UNIVERSE, WARMUP

OUT = Path(__file__).resolve().parent.parent / "docs" / "data" / "backtest.json"
START_CASH, COST = 100_000.0, 0.0005


def simulate(bot, ind, dates, start=0, rules=RULES, mac=None, shadow=None, entries=None, own_lessons=True):
    pos_of = {s: {d: i for i, d in enumerate(x["d"])} for s, x in ind.items()}
    cash, positions, curve, trades = START_CASH, {}, [], []
    peak, sells, buys, last, exposure = START_CASH, {}, [], {}, []
    level, brain, seen = "medvind", None, []
    for n, d in enumerate(dates[start:]):
        seen.append(d)
        idx = {s: m[d] for s, m in pos_of.items() if d in m and m[d] >= WARMUP}
        # 1) Udfør gårsdagens beslutninger til dagens åbningskurs.
        for s, why in list(sells.items()):
            if s in idx:
                p, px = positions.pop(s), ind[s]["o"][idx[s]] * (1 - COST)
                cash += p["qty"] * px
                trades.append({"s": s, "in": p["date"], "out": d, "ret": px / p["entry"] - 1, "pnl": p["qty"] * (px - p["entry"]), "symbol": s, "r": (px - p["entry"]) / p["risk"], "level": p["level"],
                               "days": p["days"], "why": why, "signals": p["signals"]})
        for b in buys:
            s = b["symbol"]
            if s in idx:
                px = ind[s]["o"][idx[s]] * (1 + COST)
                qty = min(b["qty"], int(cash // px))
                if qty > 0:
                    cash -= qty * px
                    positions[s] = {"qty": qty, "entry": px, "stop": b["stop"], "date": d, "days": 0, "signals": b["signals"],
                                    "risk": max(px - b["stop"], 0.25 * float(ind[s]["atr"][idx[s]])), "level": level}
        # 2) Opgør formuen ved lukketid.
        for s, i in idx.items():
            last[s] = float(ind[s]["c"][i])
        held = sum(p["qty"] * last[s] for s, p in positions.items())
        equity = cash + held
        peak = max(peak, equity)
        curve.append((d, round(equity, 2)))
        exposure.append(held / equity)
        # 3) Beslut, hvad der skal ske i morgen.
        ctx = {}
        if mac:
            level = mac[d]["level"]
            ctx.update(macro.LEVELS[level])
        if shadow is not None:
            if brain is None or n % 5 == 0 or brain.level != level:
                k = dates.index(d)
                brain = learn.Brain(shadow, trades if own_lessons else [], d, dates[max(0, k - learn.WINDOW)], level)
            ctx["brain"] = brain
            if mac and not brain.brake:
                ctx.update(macro.LEVELS["medvind"])
        if own_lessons and (mac or shadow is not None):
            ctx["blocked"] = learn.quarantine(trades, seen)
            ctx["risk"] = ctx.get("risk", 1) * learn.humility(trades)
        sells, buys, _ = decide(bot, ind, idx, positions, equity, peak, rules, ctx, entries)
    return curve, trades, float(np.mean(exposure))


def stats(curve, trades=(), exposure=1.0):
    v = np.array([p for _, p in curve])
    r = np.diff(v) / v[:-1]
    out = {"total": v[-1] / v[0] - 1, "cagr": (v[-1] / v[0]) ** (252 / len(r)) - 1,
           "maxdd": float((v / np.maximum.accumulate(v) - 1).min()),
           "sharpe": float(r.mean() / r.std() * 252 ** 0.5) if r.std() else 0.0, "exposure": exposure}
    if len(trades):
        w = [t["ret"] for t in trades if t["ret"] > 0]
        ls = [t["ret"] for t in trades if t["ret"] <= 0]
        out.update(trades=len(trades), winrate=len(w) / len(trades), avg_win=float(np.mean(w or [0])),
                   avg_loss=float(np.mean(ls or [0])), avg_days=float(np.mean([t["days"] for t in trades])))
    return {k: (round(x, 4) if isinstance(x, float) else x) for k, x in out.items()}


def benchmark(x, dates):
    m = dict(zip(x["d"], x["c"]))
    ds = [d for d in dates if d in m]
    return [(d, round(START_CASH * float(m[d]) / float(m[ds[0]]), 2)) for d in ds]


def main():
    from alpaca import Alpaca
    api = Alpaca("ALPACA_A_KEY", "ALPACA_A_SECRET")  # kun til at hente kursdata
    raw = {s: ta.compute(b) for s, b in api.daily_bars(UNIVERSE + macro.ETFS, start="2016-01-04").items() if len(b["d"]) > WARMUP}
    etf = {s: raw.pop(s) for s in macro.ETFS if s in raw}
    ind, spy = raw, etf["SPY"]
    macro.tag_sectors(ind, etf)
    mac = macro.compute(etf, ind, {k: macro.fred(k) for k in macro.FRED})
    dates = spy["d"][WARMUP:]
    lv = [mac[d]["level"] for d in dates]
    result = {"start_cash": START_CASH, "cost": COST, "from": dates[0], "to": dates[-1], "curves": {}, "stats": {}, "years": {}, "before": {},
              "weather": {k: round(lv.count(k) / len(lv), 3) for k in macro.LEVELS}}
    print("vejr", result["weather"], "i dag", mac[dates[-1]])
    curves = {}
    for k, bot in BOTS.items():
        sh, ent = learn.shadows(bot, ind, mac, WARMUP)
        for name, kw in (("uden", {}), ("kun makro", {"mac": mac, "own_lessons": False}), ("kun signaler", {"shadow": sh, "own_lessons": False}), ("egne fejl", {"shadow": [], "own_lessons": True}), ("det hele", {"mac": mac, "shadow": sh})):
            c, trades, exp = simulate(bot, ind, dates, entries=ent, **kw)
            z = stats(c, trades, exp)
            print(k, f"{name:13s}", {q: round(float(v), 3) for q, v in z.items()})
            if name == "uden":
                result["before"][k] = z
        curves[k], result["stats"][k] = c, z
    curves["SPY"] = benchmark(spy, dates)
    result["stats"]["SPY"] = stats(curves["SPY"])
    for k, c in curves.items():
        end = {}
        for d, v in c:
            end[d[:4]] = v
        prev_v = START_CASH
        result["years"][k] = {}
        for y, v in end.items():
            result["years"][k][y] = round(v / prev_v - 1, 4)
            prev_v = v
        result["curves"][k] = c[::5] + ([c[-1]] if (len(c) - 1) % 5 else [])  # én værdi pr. uge
        print(k, result["stats"][k])
    print(json.dumps(result["years"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, default=float))


if __name__ == "__main__":
    main()
