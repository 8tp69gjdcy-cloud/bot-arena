"""Hele markedet: de 300 mest handlede amerikanske aktier. Fonde og ETF'er er sorteret fra.

Listen laves én gang om måneden til de rigtige kørsler. Til testen laves en liste for hvert år ud fra
december året før, også med aktier, der siden er forsvundet fra børsen. Ellers ville testen kende fremtiden."""
import re
from datetime import datetime, timedelta

SIZE = 300
MIN_PRICE = 5
FUND = re.compile(r"\b(ETF|ETN|ETP|Fund|Funds|Trust|iShares|ProShares|Direxion|SPDR|Vanguard|Invesco|WisdomTree|GraniteShares|YieldMax|VanEck|"
                  r"Global X|2X|3X|1\.5X|Ultra|UltraPro|Leveraged|Daily|Index|Notes|Warrant|Warrants|Unit|Units|Rights|Preferred|Acquisition|T-Rex|Tradr|Defiance)\b", re.I)


def stocks(api):
    """Alle almindelige aktier, også afnoterede."""
    out = set()
    for status in ("active", "inactive"):
        for a in api.assets(status):
            if a.get("exchange") in ("NYSE", "NASDAQ", "AMEX") and re.fullmatch(r"[A-Z]{1,5}(\.[AB])?", a["symbol"]) and not FUND.search(a.get("name") or ""):
                out.add(a["symbol"])
    return sorted(out - {"GOOG", "BRK.A", "FOX", "NWS"})  # to slags aktier i samme selskab


def top(api, symbols, day, n=SIZE):
    """De mest handlede i de to uger op til en dato."""
    start = (datetime.fromisoformat(day) - timedelta(days=14)).strftime("%Y-%m-%d")
    bars = api.daily_bars(symbols, start, day)
    turn = {s: sum(c * v for c, v in zip(b["c"], b["v"])) / len(b["c"]) for s, b in bars.items() if len(b["c"]) >= 5 and b["c"][-1] >= MIN_PRICE}
    return sorted(turn, key=turn.get, reverse=True)[:n]
