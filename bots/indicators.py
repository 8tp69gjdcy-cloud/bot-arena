"""Tekniske indikatorer og mønstre på dagskurser (OHLCV).

Alt er bagudskuende: værdien på dag i bruger kun data til og med dag i.
Input: dict med numpy-arrays o, h, l, c, v (og liste d med datoer).
"""
import numpy as np


def sma(x, n):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def smooth(x, alpha, seed):
    """Eksponentiel udjævning, der starter med gennemsnittet af de første `seed` værdier."""
    out = np.full(len(x), np.nan)
    ok = np.where(~np.isnan(x))[0]
    if len(ok) < seed:
        return out
    s = ok[0]
    val = float(np.mean(x[s:s + seed]))
    out[s + seed - 1] = val
    for i in range(s + seed, len(x)):
        val += alpha * (x[i] - val)
        out[i] = val
    return out


def ema(x, n):
    return smooth(x, 2 / (n + 1), n)


def wilder(x, n):
    return smooth(x, 1 / n, n)


def prev(x, k=1):
    out = np.full(len(x), np.nan)
    out[k:] = x[:-k]
    return out


def roll_max(x, n):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = np.lib.stride_tricks.sliding_window_view(x, n).max(axis=1)
    return out


def roll_min(x, n):
    return -roll_max(-x, n)


def rsi(c, n=14):
    d = np.diff(c, prepend=np.nan)
    up, dn = wilder(np.where(np.isnan(d), np.nan, np.maximum(d, 0)), n), wilder(np.where(np.isnan(d), np.nan, np.maximum(-d, 0)), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(up + dn == 0, 50.0, 100 * up / (up + dn))


def atr_adx(h, l, c, n=14):
    pc, ph, pl = prev(c), prev(h), prev(l)
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    up, dn = h - ph, pl - l
    pdm = np.where(np.isnan(up), np.nan, np.where((up > dn) & (up > 0), up, 0.0))
    ndm = np.where(np.isnan(up), np.nan, np.where((dn > up) & (dn > 0), dn, 0.0))
    atr = wilder(tr, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        pdi, ndi = 100 * wilder(pdm, n) / atr, 100 * wilder(ndm, n) / atr
        dx = 100 * abs(pdi - ndi) / (pdi + ndi)
    return atr, wilder(np.where(np.isfinite(dx), dx, np.nan), n), pdi, ndi


def pivots(h, l, k=3):
    """Bunde og toppe: laveste/højeste punkt med k dage på hver side.
    Et punkt kendes først k dage senere; det skal kalderen tage højde for."""
    n = len(l)
    lows, highs = [], []
    for j in range(k, n - k):
        if l[j] == l[j - k:j + k + 1].min():
            lows.append(j)
        if h[j] == h[j - k:j + k + 1].max():
            highs.append(j)
    return np.array(lows, int), np.array(highs, int)


PIVOT_K = 3


def compute(b):
    """Beregner alle indikatorer for én aktie."""
    o, h, l, c, v = (np.asarray(b[k], float) for k in "ohlcv")
    x = {"d": b["d"], "o": o, "h": h, "l": l, "c": c, "v": v}
    x["sma20"], x["sma50"], x["sma200"] = sma(c, 20), sma(c, 50), sma(c, 200)
    x["ema10"] = ema(c, 10)
    line = ema(c, 12) - ema(c, 26)
    x["macd"], x["macd_sig"] = line, ema(line, 9)
    x["macd_hist"] = x["macd"] - x["macd_sig"]
    x["rsi"], x["rsi2"] = rsi(c, 14), rsi(c, 2)
    x["atr"], x["adx"], x["pdi"], x["ndi"] = atr_adx(h, l, c)
    sd = np.full(len(c), np.nan)
    if len(c) >= 20:
        sd[19:] = np.lib.stride_tricks.sliding_window_view(c, 20).std(axis=1)
    x["bb_up"], x["bb_low"] = x["sma20"] + 2 * sd, x["sma20"] - 2 * sd
    x["bb_width"] = 4 * sd / x["sma20"]
    x["bb_width_min"] = roll_min(np.nan_to_num(x["bb_width"], nan=9.0), 60)
    x["hh20"], x["hh55"] = prev(roll_max(h, 20)), prev(roll_max(h, 55))
    x["ll20"] = prev(roll_min(l, 20))
    x["hh252"] = roll_max(h, 252)
    x["vol20"] = prev(sma(v, 20))
    x["ret126"] = c / prev(c, 126) - 1
    x["plow"], x["phigh"] = pivots(h, l, PIVOT_K)
    return x


# --- lysestager og mønstre ---------------------------------------------------

def bullish_candle(x, i):
    """Navnet på et vendende lysestage-mønster på dag i, ellers None."""
    o, h, l, c = x["o"], x["h"], x["l"], x["c"]
    if i < 3:
        return None
    body, rng = abs(c[i] - o[i]), h[i] - l[i]
    if rng <= 0:
        return None
    if c[i] > o[i] and c[i - 1] < o[i - 1] and c[i] >= o[i - 1] and o[i] <= c[i - 1]:
        return "bullish engulfing"
    if min(o[i], c[i]) - l[i] >= 2 * max(body, 0.05 * rng) and h[i] - max(o[i], c[i]) <= 0.3 * rng and body <= 0.4 * rng:
        return "hammer"
    b2 = abs(c[i - 2] - o[i - 2])
    if (c[i - 2] < o[i - 2] and b2 > 0.5 * (h[i - 2] - l[i - 2]) and abs(c[i - 1] - o[i - 1]) < 0.4 * b2
            and c[i] > o[i] and c[i] > (o[i - 2] + c[i - 2]) / 2):
        return "morgenstjerne"
    return None


def known_lows(x, i, back=120):
    p = x["plow"]
    return p[(p <= i - PIVOT_K) & (p >= i - back)]


def known_highs(x, i, back=120):
    p = x["phigh"]
    return p[(p <= i - PIVOT_K) & (p >= i - back)]


def support_touches(x, i):
    """Antal tidligere bunde (støtte) inden for 0,75 ATR af de seneste 3 dages lavpunkt."""
    low = x["l"][i - 2:i + 1].min()
    lows = known_lows(x, i - 5)
    return int((abs(x["l"][lows] - low) <= 0.75 * x["atr"][i]).sum())


def rsi_divergence(x, i):
    """Kursen laver en lavere (eller lige så lav) bund, men RSI laver en højere bund."""
    seg = x["l"][i - 4:i + 1]
    j = i - 4 + int(seg.argmin())
    lows = known_lows(x, j - 2, 40)
    if not len(lows):
        return False
    p = lows[-1]
    return bool(x["l"][j] <= x["l"][p] and x["rsi"][j] > x["rsi"][p] + 3 and x["rsi"][p] < 45)


def double_bottom(x, i):
    """To bunde i samme niveau (10-60 dage imellem), og kursen bryder toppen mellem dem."""
    lows = known_lows(x, i, 80)
    if len(lows) < 2:
        return False
    b = lows[-1]
    for a in lows[:-1][::-1]:
        if 10 <= b - a <= 60 and abs(x["l"][a] - x["l"][b]) <= 0.8 * x["atr"][i]:
            neck = x["h"][a:b + 1].max()
            deep = neck - min(x["l"][a], x["l"][b]) >= 2 * x["atr"][i]
            return bool(deep and x["c"][i] > neck >= x["c"][i - 1])
    return False


def mirror(b):
    """Vender grafen på hovedet (1/kurs). Et fald ligner så en stigning, og de samme regler finder short-signaler."""
    inv = lambda k: 1 / np.asarray(b[k], float)
    return {"d": b["d"], "o": inv("o"), "h": inv("l"), "l": inv("h"), "c": inv("c"), "v": b["v"]}


def pair(ind, s, b):
    """Lægger aktien i ind to gange: "AAPL" (køb) og "-AAPL" (short)."""
    ind[s] = compute(b)
    ind["-" + s] = compute(mirror(b))


def real(s, v):
    """Fra spejlkurs til rigtig kurs."""
    return 1 / v if s[0] == "-" else v
