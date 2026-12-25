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
VARIANTS = [
    ("A rs t3,5", TrendHunter(rs=True), R()), ("A rs t3,5 2%", TrendHunter(rs=True), R(risk=.02)),
    ("A rs t5 uden sma50", TrendHunter(rs=True, trail=5, brk=None), R(risk=.02)),
    ("A rs t7 uden sma50", TrendHunter(rs=True, trail=7, brk=None), R(risk=.02)),
    ("A rs t7 uden sma50 6 pos", TrendHunter(rs=True, trail=7, brk=None), R(risk=.03, max_positions=6)),
    ("B run trend 1%", ReversalHunter(need=2, target="run"), R()),
    ("B run trend 1,5%", ReversalHunter(need=2, target="run"), R(risk=.015)),
    ("B run trend uden be", ReversalHunter(need=2, target="run", be=False), R()),
]
if __name__ == "__main__":
    for n, b, r in VARIANTS:
        show(n, *simulate(b, ind, dates, rules=r))
