"""Sammenligner varianter af kontrarian-strategien. Handler ikke, henter kun kurser.

Perioden deles i to: "træning" (første 2/3) og "test" (sidste 1/3), så vi kan se,
om en variant også virker på data, den ikke er valgt ud fra.
"""
from alpaca import Alpaca
from backtest import START_CASH, WARMUP, simulate
from strategies import UNIVERSE


def make(lookback, trend=200, holdings=5, uptrend_63=False, zscore=False):
    def strat(closes):
        scores = {}
        for sym, series in closes.items():
            prices = [p for _, p in series]
            if len(prices) < max(trend, 64):
                continue
            if trend and prices[-1] < sum(prices[-trend:]) / trend:
                continue
            if uptrend_63 and prices[-1] <= prices[-64]:
                continue
            if zscore:
                win = prices[-lookback:]
                m = sum(win) / lookback
                sd = (sum((x - m) ** 2 for x in win) / lookback) ** 0.5 or 1
                scores[sym] = (prices[-1] - m) / sd
            else:
                scores[sym] = prices[-1] / prices[-1 - lookback] - 1
        ranked = sorted((s for s in scores if scores[s] < 0), key=scores.get)
        return ranked[:holdings]
    return strat


VARIANTS = {
    "gammel B: 5d fald, >200d": make(5),
    "nu: 3d fald, >200d": make(3),
    "10d fald, >200d": make(10),
    "21d fald, >200d": make(21),
    "5d fald, >200d, 10 aktier": make(5, holdings=10),
    "5d fald, >200d, op 3 mdr": make(5, uptrend_63=True),
    "3d fald, >200d, op 3 mdr": make(3, uptrend_63=True),
    "20d z-score, >200d": make(20, zscore=True),
    "20d z-score, >200d, op 3 mdr": make(20, zscore=True, uptrend_63=True),
    "10d fald, >200d, op 3 mdr": make(10, uptrend_63=True),
}


def ret(curve, a, b):
    return curve[b][1] / curve[a][1] - 1


def main():
    api = Alpaca("ALPACA_A_KEY", "ALPACA_A_SECRET")
    raw = api.daily_closes(UNIVERSE + ["SPY"], days=365 * 3 + WARMUP * 2)
    closes = {s: dict(series) for s, series in raw.items() if series}
    dates = sorted(set.intersection(*(set(c) for c in closes.values())))
    stocks = {s: c for s, c in closes.items() if s != "SPY"}
    spy = [(d, START_CASH * closes["SPY"][d] / closes["SPY"][dates[WARMUP]]) for d in dates[WARMUP:]]
    n = len(spy); cut = n * 2 // 3
    print(f"Træning {spy[0][0]}–{spy[cut][0]}, test {spy[cut][0]}–{spy[-1][0]}")
    print(f"{'variant':34s} {'træning':>9s} {'test':>9s} {'hele':>9s}")
    print(f"{'SPY':34s} {ret(spy,0,cut):9.1%} {ret(spy,cut,n-1):9.1%} {ret(spy,0,n-1):9.1%}")
    for name, strat in VARIANTS.items():
        c = simulate(strat, stocks, dates)
        print(f"{name:34s} {ret(c,0,cut):9.1%} {ret(c,cut,n-1):9.1%} {ret(c,0,n-1):9.1%}")


if __name__ == "__main__":
    main()
