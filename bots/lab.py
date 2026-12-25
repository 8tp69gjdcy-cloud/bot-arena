"""Afprøver få, på forhånd valgte varianter på nyere kurser. Handler ikke."""
import indicators as ta
from alpaca import Alpaca
from backtest import benchmark, simulate, stats
from engine import RULES
from strategies import UNIVERSE, WARMUP, ReversalHunter, TrendHunter

api = Alpaca("ALPACA_A_KEY", "ALPACA_A_SECRET")
raw = api.daily_bars(UNIVERSE + ["SPY"], start="2016-01-04")
ind = {s: ta.compute(b) for s, b in raw.items() if len(b["d"]) > WARMUP}
spy = ind.pop("SPY")
dates = spy["d"][WARMUP:]
print(len(ind), "aktier", dates[0], dates[-1])
cut = next(i for i, d in enumerate(dates) if d >= "2018-02-08")


def show(name, curve, trades=(), exp=1.0):
    seg = [(a, b) for a, b in ((cut, len(curve) // 2 + cut // 2), (len(curve) // 2 + cut // 2, len(curve) - 1))]
    z = stats(curve[cut:], trades, exp)
    print(f"{name:32s} total {z['total']:8.1%} cagr {z['cagr']:6.1%} dd {z['maxdd']:6.1%} sharpe {z['sharpe']:.2f} eksp {exp:.0%} n {len(trades)} "
          + " ".join(f"{curve[a][0][:7]}->{curve[b][0][:7]} {curve[b][1] / curve[a][1] - 1:.0%}" for a, b in seg), flush=True)


show("SPY", benchmark(spy, dates))
R = lambda **k: {**RULES, **k}
for n, b, r in [
    ("A 3,5 ATR 1%", TrendHunter(), RULES), ("A 3,5 ATR 2%", TrendHunter(), R(risk=.02)), ("A 5 ATR 2%", TrendHunter(trail=5), R(risk=.02)),
    ("B band need3 1%", ReversalHunter(), RULES),
    ("B run need2 trend 1%", ReversalHunter(need=2, target="run"), RULES), ("B run need2 1%", ReversalHunter(need=2, target="run", trend=False), RULES),
    ("B run need2 trend 2%", ReversalHunter(need=2, target="run"), R(risk=.02)), ("B run need2 2%", ReversalHunter(need=2, target="run", trend=False), R(risk=.02)),
]:
    show(n, *simulate(b, ind, dates, rules=r))
