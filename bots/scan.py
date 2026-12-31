"""Hele markedet: alle almindelige aktier på NYSE, NASDAQ og AMEX. Fonde og ETF'er er sorteret fra.

Hvilke af dem der er nemme nok at handle, afgøres hver dag i data.py ud fra pris og omsætning."""
import re

FUND = re.compile(r"\b(ETF|ETN|ETP|Fund|Funds|Trust|iShares|ProShares|Direxion|SPDR|Vanguard|Invesco|WisdomTree|GraniteShares|YieldMax|VanEck|"
                  r"Global X|2X|3X|1\.5X|Ultra|UltraPro|Leveraged|Daily|Index|Notes|Warrant|Warrants|Unit|Units|Rights|Preferred|Acquisition|T-Rex|Tradr|Defiance)\b", re.I)


def stocks(api, gone=False):
    """gone: tag også aktier med, der er forsvundet fra børsen. Ellers ville testen kende fremtiden."""
    out = set()
    for status in ("active", "inactive") if gone else ("active",):
        for a in api.assets(status):
            if a.get("exchange") in ("NYSE", "NASDAQ", "AMEX") and re.fullmatch(r"[A-Z]{1,5}(\.[AB])?", a["symbol"]) and not FUND.search(a.get("name") or ""):
                out.add(a["symbol"])
    return sorted(out - {"GOOG", "BRK.A", "FOX", "NWS"})  # to slags aktier i samme selskab
