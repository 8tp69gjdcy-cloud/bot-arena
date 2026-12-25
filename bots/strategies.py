"""De to bots. Begge handler KUN på tekniske signaler fra kursgrafen.

Hver bot har to funktioner:
  entry(x, i) -> None eller {"score", "signals", "stop", "rank"}
  exit(x, i, pos) -> None eller en begrundelse (tekst)
x er alle indikatorer for én aktie (se indicators.compute), i er dagen.
"""
import numpy as np

import indicators as ta

# Store, likvide amerikanske aktier fra alle sektorer. Samme liste for begge bots.
UNIVERSE = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "JPM", "V",
    "UNH", "XOM", "JNJ", "PG", "MA", "HD", "COST", "KO", "PEP", "WMT",
    "BAC", "NFLX", "AMD", "CRM", "DIS",
    "ORCL", "CSCO", "INTC", "QCOM", "TXN", "ADBE", "IBM", "GE", "CAT", "BA",
    "HON", "UPS", "LOW", "MCD", "NKE", "SBUX", "TGT", "CVX", "COP", "MRK",
    "PFE", "ABT", "LLY", "GS", "MS",
]
WARMUP = 260  # handelsdage der skal til, før alle indikatorer er klar


class TrendHunter:
    """Bot A: køber styrke. Finder aktier i optrend, der bryder ud, og rider med."""
    id, name = "A", "Trendjægeren"

    def __init__(self, trail=3.5, need=3, rs=False, brk="sma50"):
        self.trail, self.need, self.rs, self.brk = trail, need, rs, brk

    def entry(self, x, i):
        c, atr = x["c"][i], x["atr"][i]
        if not (c > x["sma50"][i] > x["sma200"][i]):
            return None
        trig = []
        if c > x["hh55"][i]:
            trig.append("brud over 55-dages top")
        if c > x["hh20"][i] and (x["bb_width"][i - 5:i] <= 1.1 * x["bb_width_min"][i - 5:i]).any():
            trig.append("udbrud fra smalle Bollinger-bånd")
        if x["macd_hist"][i] > 0 >= x["macd_hist"][i - 1] and x["macd"][i] > 0:
            trig.append("MACD krydser op")
        if not trig:
            return None
        conf = []
        if x["adx"][i] > 20 and x["pdi"][i] > x["ndi"][i]:
            conf.append(f"ADX {x['adx'][i]:.0f}: stærk trend")
        if x["macd_hist"][i] > 0:
            conf.append("MACD positiv")
        if x["v"][i] > 1.2 * x["vol20"][i]:
            conf.append(f"volumen {x['v'][i] / x['vol20'][i]:.1f}x normalen")
        if 50 <= x["rsi"][i] <= 75:
            conf.append(f"RSI {x['rsi'][i]:.0f}: styrke uden overophedning")
        if c > 0.95 * x["hh252"][i]:
            conf.append("tæt på 52-ugers top")
        if len(conf) < self.need:
            return None
        return {"score": len(trig) + len(conf), "signals": trig + conf,
                "stop": c - self.trail * atr, "rank": float(np.nan_to_num(x["ret126"][i])) * (100 if self.rs else 1)}

    def update(self, x, i, pos):
        pos["high"] = max(pos.get("high", 0), float(x["c"][i]))
        pos["stop"] = max(pos["stop"], pos["high"] - self.trail * float(x["atr"][i]))

    def exit(self, x, i, pos):
        c = x["c"][i]
        if c < pos["stop"]:
            return "ramte det glidende stop"
        if self.brk == "sma50" and c < x["sma50"][i] and x["macd"][i] < 0:
            return "trenden er brudt (under 50-dages snit, MACD negativ)"
        return None


class ReversalHunter:
    """Bot B: køber vendinger. Kræver at grafen VISER en vending, ikke bare et fald."""
    id, name = "B", "Vendejægeren"

    def __init__(self, need=3, max_days=20, trend=True, stop=1.5, target="band", be=True):
        self.need, self.max_days, self.trend, self.stop, self.target, self.be = need, max_days, trend, stop, target, be

    def entry(self, x, i):
        c, atr = x["c"][i], x["atr"][i]
        if c <= x["c"][i - 1]:          # dagen skal lukke i plus
            return None
        if self.trend and c < x["sma200"][i]:
            return None
        trig = []
        candle = ta.bullish_candle(x, i)
        if candle:
            trig.append(candle)
        if x["c"][i - 1] < x["bb_low"][i - 1] and c > x["bb_low"][i]:
            trig.append("tilbage over nederste Bollinger-bånd")
        if ta.rsi_divergence(x, i):
            trig.append("bullish RSI-divergens")
        if ta.double_bottom(x, i):
            trig.append("dobbeltbund med brud over halsen")
        if not trig:
            return None
        conf = []
        if np.nanmin(x["rsi2"][i - 3:i + 1]) < 10:
            conf.append("RSI(2) var oversolgt")
        if np.nanmin(x["rsi"][i - 3:i + 1]) < 40:
            conf.append(f"RSI(14) nede i {np.nanmin(x['rsi'][i - 3:i + 1]):.0f}")
        t = ta.support_touches(x, i)
        if t:
            conf.append(f"støtte testet {t + 1} gange")
        if x["v"][i] > 1.2 * x["vol20"][i]:
            conf.append(f"volumen {x['v'][i] / x['vol20'][i]:.1f}x normalen")
        score = len(trig) + len(conf)
        if score < self.need:
            return None
        return {"score": score, "signals": trig + conf,
                "stop": min(x["l"][i - 3:i + 1].min() - 0.5 * atr, c - self.stop * atr),
                "rank": score + float(np.nan_to_num(-x["rsi"][i])) / 100}

    def update(self, x, i, pos):
        pos["high"] = max(pos.get("high", 0), float(x["c"][i]))
        # Når handlen er 2 ATR i plus, flyttes stoppet op til købskursen.
        if self.be and pos["high"] > pos["entry"] + 2 * float(x["atr"][i]):
            pos["stop"] = max(pos["stop"], pos["entry"])

    def exit(self, x, i, pos):
        c = x["c"][i]
        if c < pos["stop"]:
            return "brød støtten (stop)"
        if self.target == "band" and c >= x["bb_up"][i]:
            return "nåede målet: øverste Bollinger-bånd"
        if self.target == "swing" and x["c"][i - 1] >= x["ema10"][i - 1] and c < x["ema10"][i] and c > pos["entry"]:
            return "opsvinget mister kraft: lukker under 10-dages snit"
        if self.target != "run" and x["rsi"][i] > 70:
            return "RSI over 70: overkøbt"
        if pos["days"] >= self.max_days and c < x["sma20"][i]:
            return f"vendingen udeblev efter {pos['days']} dage"
        return None


BOTS = {"A": TrendHunter(), "B": ReversalHunter()}
