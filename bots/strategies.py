"""15 forskellige strategier. Hver er en funktion af det, der var kendt ved lukketid på dag i.

decide(D, i, p, mem, first) -> {symbol: andel af formuen} eller None (ingen ændring)
  D     alle kurser (se data.py)      p      den version, botten bruger lige nu
  mem   bottens egen hukommelse       first  True første gang: find startpositionen
Hver strategi har tre versioner. Den første er standard; botten skifter kun ved stærkt bevis (se learn.py).
"""
import numpy as np

STOCKS = "stocks"
SECTORS = ["XLK", "XLF", "XLV", "XLE", "XLP", "XLY", "XLI", "XLC", "XLB", "XLU", "XLRE"]
ETFS = sorted({"SPY", "EFA", "AGG", "BIL", "IEF", "TLT", "GLD", "DBC", "VNQ", "HYG", "QQQ", *SECTORS})
SECTOR = {s: k for k, l in {
    "tek": "AAPL MSFT NVDA AVGO AMD CRM ORCL CSCO INTC QCOM TXN ADBE IBM", "bank": "JPM BAC GS MS", "kort": "V MA",
    "medicin": "JNJ MRK PFE ABT LLY UNH", "olie": "XOM CVX COP", "hverdag": "PG KO PEP", "butik": "COST WMT TGT HD LOW",
    "forbrug": "MCD SBUX NKE", "industri": "GE CAT BA HON UPS", "medie": "GOOGL META NFLX DIS"}.items() for s in l.split()}


def ret(D, s, i, n):
    a, b = D.C[i - n, D.ix[s]], D.C[i, D.ix[s]]
    return b / a - 1 if a == a and b == b else np.nan


def equal(names, total=1.0, slots=None):
    return {s: total / (slots or len(names)) for s in names}


def dual_momentum(D, i, p, mem, first):
    if not (first or D.month_end(i)):
        return None
    us, world, safe = ret(D, "SPY", i, p), ret(D, "EFA", i, p), ret(D, "BIL", i, p)
    return {("SPY" if us >= world else "EFA") if max(us, world) > safe else "AGG": 1.0}


def five_baskets(D, i, p, mem, first):
    if not (first or D.month_end(i)):
        return None
    return {s: 0.2 for s in ("SPY", "EFA", "IEF", "DBC", "VNQ") if D.C[i, D.ix[s]] > D.C[i - p + 1:i + 1, D.ix[s]].mean()}


def sector_rotation(D, i, p, mem, first):
    if not (first or D.month_end(i)):
        return None
    r = {s: ret(D, s, i, p) for s in SECTORS}
    return equal(sorted((s for s in r if r[s] == r[s]), key=r.get, reverse=True)[:3])


def turn_of_month(D, i, p, mem, first):
    left, gone = D.days_left(i + 1), D.day_no(i + 1)      # i morgen, når der handles
    want = left < p or gone <= 3
    if want == mem.get("in") and not first:
        return None
    mem["in"] = want
    return {"SPY": 1.0} if want else {}


def overnight(D, i, p, mem, first):
    """Ejer kun om natten. Selve handlen ved luk og åbning styres af kørslen."""
    spy = D.C[:i + 1, D.ix["SPY"]]
    return {"SPY": 1.0} if p == "alle" or (p == "optrend") == (spy[-1] > spy[-200:].mean()) else {}


def low_volatility(D, i, p, mem, first):
    if not (first or D.month_end(i)):
        return None
    v = np.where(D.member(i), D.vol(i, p), np.nan)
    return equal([D.names[k] for k in np.argsort(v)[:10] if v[k] == v[k]])


def pairs(D, i, p, mem, first):
    """Finder par i samme branche, der plejer at følges ad. Køber den billige og shorter den dyre, når de skilles."""
    op = mem.setdefault("open", [])
    before = [tuple(x[:2]) for x in op]

    def spread(a, b):
        w = np.log(D.C[i - 251:i + 1, [D.ix[a], D.ix[b]]])
        s = w[:, 0] - w[:, 1]
        return (s[-1] - s.mean()) / s.std() if s.std() > 0 else np.nan
    keep = []
    for a, b, side, age in op:
        z = spread(a, b)
        if z == z and z * side < -0.5 and abs(z) < 4 and age < 60 and D.live(i, a) and D.live(i, b):
            keep.append([a, b, side, age + 1])
    if first or D.month_end(i) or not mem.get("pairs"):
        names = [s for s in SECTOR if s in D.ix and np.isfinite(D.C[i - 251:i + 1, D.ix[s]]).all()]
        L = {s: np.log(D.C[i - 251:i + 1, D.ix[s]]) for s in names}
        L = {s: v - v[0] for s, v in L.items()}
        d = sorted((float(((L[a] - L[b]) ** 2).sum()), a, b) for k, a in enumerate(names) for b in names[k + 1:] if SECTOR[a] == SECTOR[b])
        mem["pairs"] = [[a, b] for _, a, b in d[:20]]
    busy = {s for x in keep for s in x[:2]}
    for a, b in mem["pairs"]:
        if len(keep) >= 5:
            break
        z = spread(a, b)
        if a not in busy and b not in busy and z == z and p <= abs(z) < 4 and [a, b] not in [list(x) for x in before]:
            keep.append([a, b, -1 if z > 0 else 1, 0])      # 1: køb a, short b
            busy |= {a, b}
    mem["open"] = keep
    if [tuple(x[:2]) for x in keep] == before and not first:
        return None
    t = {}
    for a, b, side, _ in keep:
        t[a], t[b] = 0.2 * side, -0.2 * side
    return t


def volatility_control(D, i, p, mem, first):
    r = D.R[i - 19:i + 1, D.ix["SPY"]]
    w = round(min(1.5, p / (r.std() * 252 ** 0.5)), 2)
    if not first and abs(w - mem.get("w", 0)) < 0.15:
        return None
    mem["w"] = w
    return {"SPY": w}


def risk_parity(D, i, p, mem, first):
    if not (first or D.month_end(i)):
        return None
    names = ["SPY", "TLT", "IEF", "GLD", "DBC"]
    inv = 1 / D.R[i - p + 1:i + 1][:, [D.ix[s] for s in names]].std(axis=0)
    return {s: float(w) for s, w in zip(names, inv / inv.sum())}


def news_shock(D, i, p, mem, first):
    """Et stort spring op på høj volumen betyder, at der er kommet godt nyt. Kursen plejer at drive videre."""
    own = mem.setdefault("own", {})
    n = len(own)
    for s in [s for s, d in own.items() if d >= p or not D.live(i, s)]:
        own.pop(s)
    for s in own:
        own[s] += 1
    gone, slots = n - len(own), 10 - len(own)
    if slots > 0:
        with np.errstate(invalid="ignore", divide="ignore"):
            gap = D.O[i] / D.C[i - 1] - 1
            vol = D.V[i] / np.nanmean(D.V[i - 50:i], axis=0)
            hit = D.member(i) & (gap >= 0.04) & (D.C[i] >= D.O[i]) & (vol >= 2.5)
        new = [D.names[k] for k in sorted(np.flatnonzero(hit), key=lambda k: -vol[k]) if D.names[k] not in own][:slots]
        own.update({s: 0 for s in new})
        gone += len(new)
    return {s: 0.1 for s in own} if gone or first else None


def same_month(D, i, p, mem, first):
    """Nogle aktier plejer at klare sig godt i samme måned hvert år."""
    if not (first or D.month_end(i)):
        return None
    y, m = map(int, D.date(i + 1)[:7].split("-"))
    rows = [D.month_ret(y - k, m) for k in range(1, p + 1)]
    rows = np.array([r for r in rows if r is not None])
    if len(rows) < 3:
        return {}
    score = np.where(D.member(i) & (np.isfinite(rows).sum(axis=0) >= 3), np.nanmean(np.where(np.isfinite(rows), rows, np.nan), axis=0), np.nan)
    return equal([D.names[k] for k in np.argsort(-score)[:10] if score[k] == score[k]])


def buy_fear(D, i, p, mem, first):
    v = D.fred["VIXCLS"].at(D.date(i + 1))[-10:]
    if len(v) < 10:
        return None
    if mem.get("days") is not None:
        mem["days"] += 1
        if v[-1] < v.mean() or mem["days"] >= 15:
            mem["days"] = None
            return {}
        return None
    if v[-1] >= p * v.mean():
        mem["days"] = 0
        return {"SPY": 1.0}
    return {} if first else None


def macro_checks(D, i):
    day = D.date(i + 1)
    f = {k: D.fred[k].at(day) for k in ("T10Y3M", "UNRATE", "CPIAUCSL", "ICSA")}
    u, c = f["UNRATE"], f["CPIAUCSL"]
    m3 = np.convolve(u, np.ones(3) / 3, "valid")
    yoy = 100 * (c[12:] / c[:-12] - 1)
    ratio = D.C[i - 49:i + 1, D.ix["HYG"]] / D.C[i - 49:i + 1, D.ix["IEF"]]
    return [("Rentekurven er normal", f["T10Y3M"][-1] > 0), ("Arbejdsløsheden stiger ikke", m3[-1] - m3[-13:-1].min() < 0.5),
            ("Inflationen stiger ikke", yoy[-1] < yoy[-7] + 0.3), ("Færre nye ledige end normalt", f["ICSA"][-4:].mean() < f["ICSA"][-52:].mean() * 1.02),
            ("Kreditmarkedet er roligt", ratio[-1] > ratio.mean())]


def economist(D, i, p, mem, first):
    if not (first or D.month_end(i)):
        return None
    ch = macro_checks(D, i)
    mem["checks"] = [[a, bool(b)] for a, b in ch]
    n = sum(bool(b) for _, b in ch)
    return {"SPY": 1.0} if n >= p else {"SPY": 0.5, "IEF": 0.5} if n == p - 1 else {"IEF": 1.0}


def anti_lottery(D, i, p, mem, first):
    """Aktier med vilde spring bliver købt som lodsedler og er for dyre bagefter."""
    if not (first or D.month_end(i)):
        return None
    r = np.sort(D.R[i - 20:i + 1], axis=0)[-5:].mean(axis=0)
    score = np.where(D.member(i) & np.isfinite(r), r, -np.inf)
    return {"SPY": 1.0, **{D.names[k]: -0.4 / p for k in np.argsort(-score)[:p] if score[k] > -np.inf}}


def winter(D, i, p, mem, first):
    m = int(D.date(i + 1)[5:7])
    cold = m >= 11 or m <= 4
    if cold == mem.get("cold") and not first:
        return None
    mem["cold"] = cold
    return {p: 1.0} if cold else {"IEF": 1.0}


class Bot:
    def __init__(self, id, name, fn, versions, idea, how, exits, text):
        self.id, self.name, self.decide, self.versions = id, name, fn, versions
        self.idea, self.how, self.exits, self.text = idea, how, exits, text


# text: sådan kaldes versionerne i rapporten
BOTS = {b.id: b for b in [
    Bot("dobbelt", "Dobbelt momentum", dual_momentum, (252, 126, 189), "Ej det marked, der har klaret sig bedst. Er begge svage, så gå i obligationer.",
        "Vælger mellem USA og resten af verden efter det seneste års afkast.", "Skifter højst én gang om måneden.", ("12 måneders afkast", "6 måneders afkast", "9 måneders afkast")),
    Bot("kurve", "De fem kurve", five_baskets, (210, 150, 250), "Fordel pengene på fem slags værdier, og ej kun dem i optrend.",
        "USA, verden, obligationer, råvarer og ejendomme får 20 % hver, når kursen er over 10-måneders snit.", "Sælger en kurv, når den falder under snittet ved månedsskiftet.", ("10 måneders snit", "7 måneders snit", "12 måneders snit")),
    Bot("sektor", "Sektorhopperen", sector_rotation, (126, 63, 252), "Stærke brancher bliver ofte ved med at være stærke.",
        "Ejer de 3 bedste af 11 brancher.", "Vælger om hver måned.", ("6 måneders afkast", "3 måneders afkast", "12 måneders afkast")),
    Bot("maaned", "Månedsskiftet", turn_of_month, (1, 2, 4), "Aktier stiger mest omkring månedsskiftet, når løn og pension bliver investeret.",
        "Ejer S&P 500 fra sidste handelsdag til og med den tredje i den nye måned.", "Står i kontanter resten af tiden.", ("1 dag før", "2 dage før", "4 dage før")),
    Bot("nat", "Natteravnen", overnight, ("alle", "optrend", "nedtrend"), "En stor del af stigningerne sker, mens børsen er lukket.",
        "Køber S&P 500 sidst på dagen.", "Sælger næste dag efter åbning. Handler hver dag og betaler for det.", ("alle nætter", "kun i optrend", "kun i nedtrend")),
    Bot("kedelig", "Den kedelige", low_volatility, (252, 126, 63), "Rolige aktier giver mere for risikoen end vilde aktier.",
        "Ejer de 10 aktier med mindst udsving blandt de 300 mest handlede.", "Vælger om hver måned.", ("12 måneders udsving", "6 måneders udsving", "3 måneders udsving")),
    Bot("par", "Parhandleren", pairs, (2.0, 1.5, 2.5), "To ens firmaer, der skilles, finder ofte sammen igen.",
        "Køber den billige og shorter den dyre, når et par i samme branche er langt fra hinanden.", "Lukker, når de mødes, eller efter 60 dage.", ("afstand 2,0", "afstand 1,5", "afstand 2,5")),
    Bot("svingning", "Bremseklodsen", volatility_control, (0.15, 0.12, 0.18), "Invester meget, når markedet er roligt, og lidt, når det er uroligt.",
        "Holder udsvinget i S&P 500 omkring 15 % om året. Låner op til 50 %, når der er ro.", "Skruer op og ned, når udsvinget ændrer sig.", ("15 % udsving", "12 % udsving", "18 % udsving")),
    Bot("risiko", "Ligevægten", risk_parity, (60, 120, 20), "Lad ingen enkelt slags værdi bestemme det hele.",
        "Deler risikoen mellem aktier, lange og korte obligationer, guld og råvarer.", "Justerer hver måned.", ("3 måneders udsving", "6 måneders udsving", "1 måneds udsving")),
    Bot("nyhed", "Nyhedsjægeren", news_shock, (40, 20, 60), "Kursen reagerer for langsomt på store gode nyheder.",
        "Køber aktier, der åbner mindst 4 % højere på mindst 2,5 gange normal volumen og holder springet dagen ud.", "Sælger efter 40 handelsdage.", ("40 dage", "20 dage", "60 dage")),
    Bot("aarstid", "Årstidsbotten", same_month, (5, 3, 8), "Nogle aktier har en god måned, der gentager sig hvert år.",
        "Ejer de 10 aktier, der har klaret sig bedst i samme måned de seneste år.", "Skifter alle hver måned.", ("5 års mønster", "3 års mønster", "8 års mønster")),
    Bot("frygt", "Frygtkøberen", buy_fear, (1.15, 1.10, 1.25), "Når alle er bange, er aktier ofte for billige.",
        "Køber S&P 500, når frygtindekset VIX springer mindst 15 % over sit 10-dages snit.", "Sælger, når frygten er under snittet, eller efter 15 dage.", ("15 % spring", "10 % spring", "25 % spring")),
    Bot("oekonom", "Økonomen", economist, (4, 3, 5), "Aktier klarer sig bedst, når økonomien er sund.",
        "Tjekker rentekurve, arbejdsløshed, inflation, nye ledige og kreditmarked. Ejer aktier, når mindst 4 af 5 er gode.", "Flytter over i obligationer, når økonomien skranter.", ("4 af 5 tjek", "3 af 5 tjek", "5 af 5 tjek")),
    Bot("lotteri", "Anti-lotteriet", anti_lottery, (5, 10, 3), "Aktier med vilde spring købes som lodsedler og er for dyre.",
        "Ejer S&P 500 og shorter de 5 aktier med de vildeste spring for 40 % af formuen.", "Vælger om hver måned.", ("5 aktier", "10 aktier", "3 aktier")),
    Bot("vinter", "Vinterbotten", winter, ("SPY", "QQQ", "XLI"), "Aktier har historisk klaret sig bedst fra november til april.",
        "Ejer S&P 500 om vinteren.", "Skifter til obligationer fra maj til oktober.", ("S&P 500", "Nasdaq", "industri")),
]}
