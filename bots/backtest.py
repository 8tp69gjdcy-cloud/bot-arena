"""Backtest af begge strategier på historiske dagskurser (ca. 3 år).

Rebalancerer hver handelsdag ved lukkekurs, lige vægt, ingen kurtage.
Skriver resultatet til docs/data/backtest.json, så dashboardet kan vise det.
"""
import json
from pathlib import Path

from alpaca import Alpaca
from strategies import INVESTED, STRATEGIES, UNIVERSE

OUT = Path(__file__).resolve().parent.parent / "docs" / "data" / "backtest.json"
START_CASH = 100_000.0
WARMUP = 200  # dage der bruges til at beregne signaler før start


def simulate(strategy, closes, dates):
    """closes: {symbol: {dato: kurs}}, alle symboler har kurser på alle `dates`."""
    series = {s: [(d, closes[s][d]) for d in dates] for s in closes}
    value, holdings, curve = START_CASH, [], []
    for i in range(WARMUP, len(dates)):
        # Afkast fra i går til i dag på de aktier, der blev valgt i går.
        if holdings:
            ret = sum(closes[s][dates[i]] / closes[s][dates[i - 1]] - 1 for s in holdings) / len(holdings)
            value *= 1 + ret * INVESTED
        curve.append((dates[i], round(value, 2)))
        # Vælg morgendagens aktier ud fra kurserne til og med i dag.
        holdings = strategy({s: ser[: i + 1] for s, ser in series.items()})
    return curve


def main():
    api = Alpaca("ALPACA_A_KEY", "ALPACA_A_SECRET")  # kun til at hente kursdata
    raw = api.daily_closes(UNIVERSE + ["SPY"], days=365 * 3 + WARMUP * 2)
    closes = {s: dict(series) for s, series in raw.items() if series}
    # Brug kun dage hvor alle aktier har en kurs.
    dates = sorted(set.intersection(*(set(c) for c in closes.values())))

    stocks = {s: c for s, c in closes.items() if s != "SPY"}
    result = {"start_cash": START_CASH, "curves": {}}
    for bot_id, strat in STRATEGIES.items():
        result["curves"][bot_id] = simulate(strat, stocks, dates)
    spy0 = closes["SPY"][dates[WARMUP]]
    result["curves"]["SPY"] = [(d, round(START_CASH * closes["SPY"][d] / spy0, 2)) for d in dates[WARMUP:]]

    for k, c in result["curves"].items():
        print(f"{k}: {c[0][0]} → {c[-1][0]}  slutværdi {c[-1][1]:,.0f} USD ({c[-1][1] / START_CASH - 1:+.1%})")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result))


if __name__ == "__main__":
    main()
