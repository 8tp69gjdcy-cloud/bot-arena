"""Backtest: samme regler som live. Signal ved lukketid, handel til næste dags
åbningskurs, og 0,05 % i omkostning pr. handel (spread og glidning)."""
import json
from pathlib import Path

import numpy as np

import indicators as ta
from engine import RULES, decide
from strategies import BOTS, UNIVERSE, WARMUP

OUT = Path(__file__).resolve().parent.parent / "docs" / "data" / "backtest.json"
START_CASH, COST = 100_000.0, 0.0005


def simulate(bot, ind, dates, start=0, rules=RULES):
    pos_of = {s: {d: i for i, d in enumerate(x["d"])} for s, x in ind.items()}
    cash, positions, curve, trades = START_CASH, {}, [], []
    peak, sells, buys, last, exposure = START_CASH, {}, [], {}, []
    for d in dates[start:]:
        idx = {s: m[d] for s, m in pos_of.items() if d in m and m[d] >= WARMUP}
        # 1) Udfør gårsdagens beslutninger til dagens åbningskurs.
        for s, why in list(sells.items()):
            if s in idx:
                p, px = positions.pop(s), ind[s]["o"][idx[s]] * (1 - COST)
                cash += p["qty"] * px
                trades.append({"s": s, "in": p["date"], "out": d, "ret": px / p["entry"] - 1, "pnl": p["qty"] * (px - p["entry"]),
                               "days": p["days"], "why": why, "signals": p["signals"]})
        for b in buys:
            s = b["symbol"]
            if s in idx:
                px = ind[s]["o"][idx[s]] * (1 + COST)
                qty = min(b["qty"], int(cash // px))
                if qty > 0:
                    cash -= qty * px
                    positions[s] = {"qty": qty, "entry": px, "stop": b["stop"], "date": d, "days": 0, "signals": b["signals"]}
        # 2) Opgør formuen ved lukketid.
        for s, i in idx.items():
            last[s] = float(ind[s]["c"][i])
        held = sum(p["qty"] * last[s] for s, p in positions.items())
        equity = cash + held
        peak = max(peak, equity)
        curve.append((d, round(equity, 2)))
        exposure.append(held / equity)
        # 3) Beslut, hvad der skal ske i morgen.
        sells, buys, _ = decide(bot, ind, idx, positions, equity, peak, rules)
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


def signal_lab(ind, horizon=10):
    """Hvor godt har hvert køb-signal virket? Gennemsnitligt afkast 10 dage efter, mod alle dage."""
    lab, base = {"A": {}, "B": {}}, []
    for x in ind.values():
        for i in range(WARMUP, len(x["c"]) - horizon - 1):
            fwd = x["c"][i + 1 + horizon] / x["o"][i + 1] - 1
            base.append(fwd)
            for k, bot in BOTS.items():
                e = bot.entry(x, i)
                for sig in (e["signals"] if e else ()):
                    lab[k].setdefault(signal_key(sig), []).append(fwd)
    out = {"horizon": horizon, "base": round(float(np.mean(base)), 5), "base_hit": round(float(np.mean(np.array(base) > 0)), 4)}
    for k in lab:
        out[k] = sorted(({"signal": s, "n": len(f), "avg": round(float(np.mean(f)), 5), "hit": round(float(np.mean(np.array(f) > 0)), 4)}
                         for s, f in lab[k].items()), key=lambda r: -r["avg"])
    return out


def signal_key(sig):
    for a, b in (("ADX", "ADX over 20"), ("volumen", "høj volumen"), ("RSI(14)", "RSI(14) under 40"),
                 ("RSI(2)", "RSI(2) oversolgt"), ("støtte", "støtte testet før")):
        if sig.startswith(a):
            return b
    return "RSI 50-75" if sig.startswith("RSI ") else sig


def benchmark(x, dates):
    m = dict(zip(x["d"], x["c"]))
    ds = [d for d in dates if d in m]
    return [(d, round(START_CASH * float(m[d]) / float(m[ds[0]]), 2)) for d in ds]


def main():
    from alpaca import Alpaca
    api = Alpaca("ALPACA_A_KEY", "ALPACA_A_SECRET")  # kun til at hente kursdata
    ind = {s: ta.compute(b) for s, b in api.daily_bars(UNIVERSE + ["SPY"], start="2016-01-04").items() if len(b["d"]) > WARMUP}
    spy = ind.pop("SPY")
    dates = spy["d"][WARMUP:]
    result = {"start_cash": START_CASH, "cost": COST, "from": dates[0], "to": dates[-1], "curves": {}, "stats": {}, "years": {}}
    curves = {}
    for k, bot in BOTS.items():
        curves[k], trades, exp = simulate(bot, ind, dates)
        result["stats"][k] = stats(curves[k], trades, exp)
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
    result["lab"] = signal_lab(ind)
    print(json.dumps(result["lab"], ensure_ascii=False))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
