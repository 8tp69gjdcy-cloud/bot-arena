"""Backtest: samme regler som live. Signal ved lukketid, handel til næste dags
åbningskurs, og 0,05 % i omkostning pr. handel (spread og glidning)."""
import json
from datetime import datetime
from pathlib import Path

import numpy as np

import indicators as ta
import learn
import macro
import scan
from engine import RULES, decide
from indicators import real
from strategies import BOTS, CORE, UNIVERSE, WARMUP

OUT = Path(__file__).resolve().parent.parent / "docs" / "data" / "backtest.json"
START_CASH, COST = 100_000.0, 0.0005
COST_OUT = 0.001   # aktier uden for kernen er dyrere at handle
LOAN = 0.0625      # Alpacas årlige rente på lånte penge


def TESTS(old, core_sh, sh):
    """Den sidste er den, der bruges."""
    return [
        ("gamle regler", {"rules": old, "shadow": core_sh, "core_only": True}),
        ("+ lån, ingen risikogrænse", {"rules": {**RULES, "short": False}, "shadow": core_sh, "core_only": True}),
        ("+ short", {"shadow": core_sh, "core_only": True}),
        ("+ hele markedet, risiko 3%", {"rules": {**RULES, "risk": 0.03}, "shadow": sh}),
        ("+ hele markedet", {"shadow": sh}),
    ]


def simulate(bot, ind, dates, found, rules=RULES, mac=None, shadow=None, core_only=False):
    pos_of = {s: {d: i for i, d in enumerate(x["d"])} for s, x in ind.items()}
    cash, positions, curve, trades = START_CASH, {}, [], []
    peak, outs, opens, last, gross = START_CASH, {}, [], {}, []
    level, brain = "medvind", None
    cost = lambda s: COST if s.lstrip("-") in CORE else COST_OUT
    sign = lambda s: -1 if s[0] == "-" else 1

    def close(s, v, d, why):
        """v er grafens egen kurs, spejlet for short."""
        nonlocal cash
        p = positions.pop(s)
        px, en = real(s, v) * (1 - sign(s) * cost(s)), real(s, p["entry"])
        cash += sign(s) * p["qty"] * px
        ret = sign(s) * (px / en - 1)
        trades.append({"symbol": s.lstrip("-"), "side": "short" if s[0] == "-" else "long", "in": p["date"], "out": d, "ret": ret, "pnl": sign(s) * p["qty"] * (px - en),
                       "r": learn.result_r(s, p["entry"], p["stop0"], v, p["atr"]), "level": p["level"], "days": p["days"], "why": why, "signals": p["signals"]})

    for n, d in enumerate(dates):
        idx = {s: pos_of[s][d] for s in positions if d in pos_of[s]}
        # 1) Udfør gårsdagens beslutninger til dagens åbningskurs.
        for s, why in outs.items():
            if s in idx:
                close(s, ind[s]["o"][idx[s]], d, why)
        for b in opens:
            s = b["symbol"]
            i = pos_of[s].get(d)
            if i is not None:
                v = float(ind[s]["o"][i])
                px = real(s, v) * (1 + sign(s) * cost(s))
                cash -= sign(s) * b["qty"] * px
                positions[s] = {"qty": b["qty"], "entry": real(s, px), "stop": b["stop"], "stop0": b["stop"], "date": d, "days": 0, "signals": b["signals"],
                                "atr": float(ind[s]["atr"][i]), "level": level, "quiet": 0}
        # 2) Opgør formuen ved lukketid.
        for s in list(positions):
            i = pos_of[s].get(d)
            if i is not None:
                last[s] = float(ind[s]["c"][i])
                positions[s]["quiet"] = 0
            else:
                positions[s]["quiet"] += 1
                if positions[s]["quiet"] >= 5:      # afnoteret: lukkes til sidste kurs
                    close(s, last[s], d, "aktien forsvandt fra børsen")
        worth = {s: p["qty"] * real(s, last[s]) for s, p in positions.items()}
        equity = cash + sum(sign(s) * w for s, w in worth.items())
        cash -= max(0.0, sum(w for s, w in worth.items() if s[0] != "-") - equity) * LOAN / 252
        peak = max(peak, equity)
        curve.append((d, round(equity, 2)))
        gross.append(sum(worth.values()) / equity)
        # 3) Beslut, hvad der skal ske i morgen.
        ctx = {}
        if mac:
            level = mac[d]["level"]
            ctx.update(macro.LEVELS[level])
        if shadow is not None:
            if brain is None or n % 5 == 0 or brain.level != level:
                brain = learn.Brain(shadow, trades, d, dates[max(0, n - learn.WINDOW)], level)
            ctx["brain"] = brain
            if mac and not brain.side["long"].brake:
                ctx.update(macro.LEVELS["medvind"])
            ctx["blocked"] = learn.quarantine(trades, dates[:n + 1])
        today = [(s, e) for s, e in found.get(d, []) if not core_only or s.lstrip("-") in CORE]
        idx = {s: pos_of[s][d] for s in [*positions, *(s for s, _ in today)] if d in pos_of[s]}
        outs, opens, _ = decide(bot, ind, idx, today, positions, equity, peak, d, rules, ctx)
    return curve, trades, float(np.mean(gross))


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


def pool(api, years):
    """De mest handlede aktier, som de så ud ved hvert års start. Gemmes, da fortiden ikke ændrer sig."""
    f = OUT.parent / "pool.json"
    known = json.loads(f.read_text()) if f.exists() else {}
    names = None
    for y in years:
        if str(y) not in known:
            names = names or scan.stocks(api)
            known[str(y)] = scan.top(api, names, f"{y - 1}-12-20")
            print("liste for", y, len(names), "aktier undersøgt, først", known[str(y)][:8], flush=True)
    f.write_text(json.dumps(known))
    return known


def main():
    from alpaca import Alpaca
    api = Alpaca("ALPACA_A_KEY", "ALPACA_A_SECRET")  # kun til at hente kursdata
    lists = pool(api, range(2017, datetime.now().year + 1))
    names = sorted(CORE | {s for v in lists.values() for s in v})
    sets = {y: set(v) for y, v in lists.items()}
    member = lambda s, d: s.lstrip("-") in CORE or s.lstrip("-") in sets.get(d[:4], ())
    bars = api.daily_bars(names + macro.ETFS, start="2016-01-04")
    etf = {s: ta.compute(bars.pop(s)) for s in macro.ETFS if len(bars.get(s, {"d": []})["d"]) > 60}
    ind = {}
    for s, b in bars.items():
        if len(b["d"]) > WARMUP + 5 and min(b["l"]) > 0:
            ta.pair(ind, s, b)
    core = {s: ind[s] for s in UNIVERSE if s in ind}
    spy = etf["SPY"]
    macro.tag_sectors(ind, etf)
    mac = macro.compute(etf, core, {k: macro.fred(k) for k in macro.FRED})
    dates = spy["d"][WARMUP:]
    lv = [mac[d]["level"] for d in dates]
    result = {"start_cash": START_CASH, "cost": COST, "from": dates[0], "to": dates[-1], "curves": {}, "stats": {}, "years": {}, "before": {}, "pool": len(ind) // 2,
              "weather": {k: round(lv.count(k) / len(lv), 3) for k in macro.LEVELS}}
    print("vejr", result["weather"], len(ind) // 2, "aktier i alt", flush=True)
    old = {**RULES, "risk": 0.015, "brake_drawdown": 0.10, "short": False, "gross": 0.97}
    curves = {}
    for k, bot in BOTS.items():
        sh, found = learn.shadows(bot, ind, mac, WARMUP, member)
        core_sh = [t for t in sh if t["s"].lstrip("-") in CORE]
        for side in ("long", "short"):
            r = [t["r"] for t in sh if t["side"] == side]
            print(k, side, len(r), "skyggehandler, snit R", round(float(np.mean(r)), 3), flush=True)
        for name, kw in TESTS(old, core_sh, sh):
            c, trades, exp = simulate(bot, ind, dates, found, mac=mac, **kw)
            z = stats(c, trades, exp)
            sh_t = [t for t in trades if t["side"] == "short"]
            print(k, f"{name:26s}", {q: round(float(v), 3) for q, v in z.items()}, "short", len(sh_t), round(sum(t["pnl"] for t in sh_t)),
                  "udenfor", sum(t["symbol"] not in CORE for t in trades), flush=True)
            if name == "gamle regler":
                result["before"][k] = z
        z.update(shorts=len(sh_t), short_pnl=round(sum(t["pnl"] for t in sh_t)), outside=sum(t["symbol"] not in CORE for t in trades))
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
