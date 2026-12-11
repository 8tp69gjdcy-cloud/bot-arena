"""Kører begge bots én gang: rebalancerer (hvis markedet er åbent) og logger formuen.

Brug:  python bots/run.py            # handl + log
       python bots/run.py --check    # tjek kun forbindelsen, ingen handler
"""
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

from alpaca import Alpaca
from strategies import INVESTED, STRATEGIES, UNIVERSE

HISTORY = Path(__file__).resolve().parent.parent / "docs" / "data" / "history.json"
BOTS = {
    "A": {"name": "Bot A – Momentum", "key": "ALPACA_A_KEY", "secret": "ALPACA_A_SECRET"},
    "B": {"name": "Bot B – Kontrarianer", "key": "ALPACA_B_KEY", "secret": "ALPACA_B_SECRET"},
}


def rebalance(api, targets, closes):
    acc = api.account()
    equity = float(acc["equity"])
    api.cancel_all()
    held = api.positions()
    last = {s: series[-1][1] for s, series in closes.items() if series}
    per_stock = equity * INVESTED / max(len(targets), 1)

    want = {s: math.floor(per_stock / last[s]) for s in targets if s in last}
    have = {s: int(float(p["qty"])) for s, p in held.items()}

    trades = []
    # Sælg først, så der er kontanter til køb.
    for s in sorted(set(have) | set(want)):
        diff = want.get(s, 0) - have.get(s, 0)
        if diff < 0:
            api.order(s, -diff, "sell"); trades.append(f"SÆLG {-diff} {s}")
    for s in sorted(want):
        diff = want[s] - have.get(s, 0)
        if diff > 0:
            api.order(s, diff, "buy"); trades.append(f"KØB {diff} {s}")
    return trades


def main():
    check_only = "--check" in sys.argv
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    entry = {"time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "bots": {}}

    for bot_id, cfg in BOTS.items():
        api = Alpaca(cfg["key"], cfg["secret"])
        acc = api.account()
        print(f"{cfg['name']}: forbundet til papirkonto, formue {float(acc['equity']):,.2f} USD")
        if check_only:
            continue

        trades = []
        if api.clock()["is_open"]:
            closes = api.daily_closes(UNIVERSE, days=400)
            targets = STRATEGIES[bot_id](closes)
            print(f"  Mål: {targets or 'ingen (kun kontanter)'}")
            trades = rebalance(api, targets, closes)
            for t in trades:
                print("  ", t)
        else:
            print("  Markedet er lukket – ingen handler.")

        acc = api.account()
        entry["bots"][bot_id] = {
            "equity": round(float(acc["equity"]), 2),
            "cash": round(float(acc["cash"]), 2),
            "positions": sorted(api.positions()),
            "trades": trades,
        }

    if not check_only:
        history.append(entry)
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        HISTORY.write_text(json.dumps(history, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
