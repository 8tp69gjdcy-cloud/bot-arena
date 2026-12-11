"""De to strategier. Begge returnerer en liste af aktier der skal ejes (lige vægt)."""

# Store, likvide amerikanske aktier og ETF'er. Samme univers for begge bots.
UNIVERSE = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "JPM", "V",
    "UNH", "XOM", "JNJ", "PG", "MA", "HD", "COST", "KO", "PEP", "WMT",
    "BAC", "NFLX", "AMD", "CRM", "DIS",
]
HOLDINGS = 5          # antal aktier hver bot ejer ad gangen
INVESTED = 0.95       # andel af formuen der investeres (resten er kontanter)


def momentum(closes, lookback=63, skip=5):
    """Bot A: køb de 5 aktier der er steget mest de sidste ~3 måneder
    (springer den seneste uge over). Kun aktier med positivt afkast."""
    scores = {}
    for sym, series in closes.items():
        if len(series) < lookback + 1:
            continue
        p_now, p_then = series[-1 - skip][1], series[-1 - lookback][1]
        scores[sym] = p_now / p_then - 1
    ranked = sorted((s for s in scores if scores[s] > 0), key=scores.get, reverse=True)
    return ranked[:HOLDINGS]


def contrarian(closes, lookback=3, trend=200):
    """Bot B: køb de 5 aktier der er faldet mest de seneste 3 handelsdage,
    men kun hvis de stadig ligger over deres 200-dages gennemsnit."""
    scores = {}
    for sym, series in closes.items():
        if len(series) < trend:
            continue
        prices = [p for _, p in series]
        if prices[-1] < sum(prices[-trend:]) / trend:
            continue
        scores[sym] = prices[-1] / prices[-1 - lookback] - 1
    ranked = sorted((s for s in scores if scores[s] < 0), key=scores.get)
    return ranked[:HOLDINGS]


STRATEGIES = {"A": momentum, "B": contrarian}
