"""Kører begge bots én gang på Alpacas PAPIRKONTI (falske penge).

python bots/run.py            # handl (kun når markedet er åbent) og log
python bots/run.py --plan     # vis hvad de ville gøre, ingen handler. Skriver kun analysis.json
python bots/run.py --check    # tjek kun forbindelsen
"""
import copy
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import indicators as ta
from alpaca import Alpaca
from engine import RULES, decide
from strategies import BOTS, UNIVERSE, WARMUP

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
CHART_DAYS = 90


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def save(name, obj):
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1))


def market(api):
    start = (datetime.now(timezone.utc) - timedelta(days=750)).strftime("%Y-%m-%d")
    ind = {s: ta.compute(b) for s, b in api.daily_bars(UNIVERSE + ["SPY"], start).items() if len(b["d"]) > WARMUP}
    spy = ind.pop("SPY")
    day = spy["d"][-1]
    # Kun aktier med en kurs for den seneste handelsdag er med i dagens beslutning.
    return ind, spy, day, {s: len(x["d"]) - 1 for s, x in ind.items() if x["d"][-1] == day}


def sync(st, held):
    """Papirkontoen er facit: ret antal og købskurs, og glem det, der ikke er på kontoen."""
    for s in list(st["positions"]):
        p = held.get(s)
        if not p:
            st["positions"].pop(s)
            continue
        pos = st["positions"][s]
        pos["qty"], pos["entry"] = int(float(p["qty"])), float(p["avg_entry_price"])


def chart(x, i, pos=None):
    a = max(0, i - CHART_DAYS + 1)
    r = lambda v: [None if v_ != v_ else round(float(v_), 2) for v_ in v[a:i + 1]]
    return {"d": x["d"][a:i + 1], **{k: r(x[k]) for k in ("o", "h", "l", "c", "sma50", "sma200", "bb_up", "bb_low")}}


def view(ind, idx, st, buys, sells, cands):
    """Det, dashboardet viser: hvad botten ejer og kigger på, og hvorfor."""
    out = {"positions": [], "buys": [], "watch": [], "sells": [{"symbol": s, "why": w} for s, w in sells.items()]}
    for s, p in st["positions"].items():
        if s in idx:
            out["positions"].append({"symbol": s, **{k: p.get(k) for k in ("qty", "entry", "stop", "date", "days", "signals")},
                                     "close": round(float(ind[s]["c"][idx[s]]), 2), "chart": chart(ind[s], idx[s])})
    bought = {b["symbol"] for b in buys}
    for b in buys:
        out["buys"].append({k: b[k] for k in ("symbol", "qty", "price", "stop", "signals", "score")} | {"chart": chart(ind[b["symbol"]], idx[b["symbol"]])})
    out["watch"] = [{k: c[k] for k in ("symbol", "score", "signals")} for c in cands if c["symbol"] not in bought][:6]
    return out


def main():
    plan, check = "--plan" in sys.argv, "--check" in sys.argv
    apis = {k: Alpaca(f"ALPACA_{k}_KEY", f"ALPACA_{k}_SECRET") for k in BOTS}
    for k, api in apis.items():
        print(f"{BOTS[k].name}: forbundet til papirkonto, formue {float(api.account()['equity']):,.2f} USD")
    if check:
        return
    is_open = apis["A"].clock()["is_open"]
    if not is_open and not plan:
        print("Markedet er lukket. Ingen handler.")
        return

    ind, spy, day, idx = market(apis["A"])
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    today = now[:10]
    state = load("state.json", {"season": 2, "start": None, "bots": {}})
    history, trades = load("history.json", []), load("trades.json", [])
    analysis = {"time": now, "day": day, "planned": plan, "bots": {}}
    entry = {"time": now, "season": state["season"], "spy": round(float(spy["c"][-1]), 2), "bots": {}}

    for k, bot in BOTS.items():
        api = apis[k]
        equity = float(api.account()["equity"])
        st = state["bots"].setdefault(k, {"start_equity": None, "peak": equity, "positions": {}, "last_run": None})
        if plan:
            st = copy.deepcopy(st)
        held = api.positions()
        sync(st, held)
        st["peak"] = max(st["peak"], equity)
        if not plan and st["last_run"] == today:
            print(f"{bot.name} har allerede handlet i dag.")
            continue
        old = {s: float(p["qty"]) for s, p in held.items() if s not in st["positions"]}  # rester fra den gamle strategi
        sells, buys, cands = decide(bot, ind, idx, st["positions"], equity, st["peak"])
        buys = [b for b in buys if b["symbol"] not in old]  # aldrig køb og salg af samme aktie samme dag
        analysis["bots"][k] = view(ind, idx, st, buys, sells, cands)
        print(f"{bot.name}: sælger {list(sells) + list(old)}, køber {[(b['symbol'], b['qty'], b['signals']) for b in buys]}")
        if plan:
            continue

        if st["start_equity"] is None:
            st["start_equity"], st["peak"] = round(equity, 2), equity
            state["start"] = state["start"] or {"date": today, "spy": round(float(spy["c"][-1]), 2)}
        st["last_run"] = today
        log = []

        def send(symbol, qty, side):
            try:
                api.order(symbol, qty, side)
                return True
            except RuntimeError as e:
                print("  Ordre afvist:", e)
                return False

        api.cancel_all()
        for s, q in old.items():
            if send(s, abs(int(q)) if q == int(q) else abs(q), "sell" if q > 0 else "buy"):
                log.append({"side": "SÆLG", "symbol": s, "qty": q, "why": "ryddes ud: købt af den gamle strategi"})
        for s, why in sells.items():
            p = st["positions"][s]
            if send(s, p["qty"], "sell"):
                px = float(held[s]["current_price"])
                log.append({"side": "SÆLG", "symbol": s, "qty": p["qty"], "why": why})
                trades.append({"bot": k, "symbol": s, "in": p["date"], "out": today, "days": p["days"], "entry": round(p["entry"], 2),
                               "exit": round(px, 2), "ret": round(px / p["entry"] - 1, 4), "pnl": round(p["qty"] * (px - p["entry"]), 2), "why": why, "signals": p["signals"]})
                st["positions"].pop(s)
        for b in buys:
            if send(b["symbol"], b["qty"], "buy"):
                log.append({"side": "KØB", "symbol": b["symbol"], "qty": b["qty"], "why": ", ".join(b["signals"])})
                st["positions"][b["symbol"]] = {"qty": b["qty"], "entry": b["price"], "stop": round(b["stop"], 2), "date": today, "days": 0,
                                                "signals": b["signals"]}
        entry["bots"][k] = {"equity": round(equity, 2), "positions": sorted(st["positions"]), "trades": log}
        # Gem efter hver bot, så intet går tabt, hvis den næste fejler.
        save("state.json", state)
        save("trades.json", trades)

    save("analysis.json", analysis)
    if entry["bots"] and not plan:
        history.append(entry)
        save("history.json", history)


if __name__ == "__main__":
    main()
