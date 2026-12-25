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

    def __init__(self, trail=5, need=3):
        self.trail, self.need = trail, need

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
            conf.append(f"volumen {x['v'][i] / x['vol20'][i]:.1f} gange normalen".replace(".", ","))
        if 50 <= x["rsi"][i] <= 75:
            conf.append(f"RSI {x['rsi'][i]:.0f}: styrke uden overophedning")
        if c > 0.95 * x["hh252"][i]:
            conf.append("tæt på 52-ugers top")
        if len(conf) < self.need:
            return None
        extra = ["sektoren er stærk"] if "sector" in x and x["sector"][i] else []
        return {"trig": trig, "conf": conf, "score": len(trig) + len(conf), "signals": trig + conf + extra,
                "stop": c - self.trail * atr, "rank": float(np.nan_to_num(x["ret126"][i]))}  # stærkest de sidste 6 måneder først

    def judge(self, e, brain):
        """Dømmer en opskrift med det, botten har lært. None = køb ikke. Ellers en rangering."""
        w = [brain.weight(k) for k in e["conf"]]
        if not any(brain.weight(k) for k in e["trig"]) or sum(v > 0 for v in w) < self.need:
            return None
        ws = [brain.weight(k) for k in e["signals"]]
        return e["rank"] * sum(ws) / len(ws)

    def update(self, x, i, pos):
        pos["high"] = max(pos.get("high", 0), float(x["c"][i]))
        pos["stop"] = max(pos["stop"], pos["high"] - self.trail * float(x["atr"][i]))

    def exit(self, x, i, pos):
        c = x["c"][i]
        if c < pos["stop"]:
            return "ramte det glidende stop"
        return None


class ReversalHunter:
    """Bot B: køber vendinger. Kræver at grafen VISER en vending, ikke bare et fald."""
    id, name = "B", "Vendejægeren"

    def __init__(self, need=2, max_days=20):
        self.need, self.max_days = need, max_days

    def entry(self, x, i):
        c, atr = x["c"][i], x["atr"][i]
        if c <= x["c"][i - 1]:          # dagen skal lukke i plus
            return None
        if c < x["sma200"][i]:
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
            conf.append(f"volumen {x['v'][i] / x['vol20'][i]:.1f} gange normalen".replace(".", ","))
        score = len(trig) + len(conf)
        if score < self.need:
            return None
        extra = ["sektoren er stærk"] if "sector" in x and x["sector"][i] else []
        return {"trig": trig, "conf": conf, "score": score, "signals": trig + conf + extra,
                "stop": min(x["l"][i - 3:i + 1].min() - 0.5 * atr, c - 1.5 * atr),
                "rank": score + float(np.nan_to_num(-x["rsi"][i])) / 100}  # flest signaler først

    def judge(self, e, brain):
        ws = [brain.weight(k) for k in e["trig"] + e["conf"]]
        if not any(brain.weight(k) for k in e["trig"]) or sum(v > 0 for v in ws) < self.need:
            return None
        return sum(brain.weight(k) for k in e["signals"])

    def update(self, x, i, pos):
        pos["high"] = max(pos.get("high", 0), float(x["c"][i]))
        # Når handlen er 2 ATR i plus, flyttes stoppet op til købskursen.
        if pos["high"] > pos["entry"] + 2 * float(x["atr"][i]):
            pos["stop"] = max(pos["stop"], pos["entry"])

    def exit(self, x, i, pos):
        c = x["c"][i]
        if c < pos["stop"]:
            return "brød støtten (stop)"
        if pos["days"] >= self.max_days and c < x["sma20"][i]:
            return f"vendingen udeblev efter {pos['days']} dage"
        return None


BOTS = {"A": TrendHunter(), "B": ReversalHunter()}
