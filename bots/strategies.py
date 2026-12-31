"""15 forskellige strategier. Alle kigger på graferne efter hver halve time og vælger selv, om de vil handle.

decide(G, t, p, mem) -> {symbol: andel af formuen} eller None (ingen ændring)
  G     alle grafer (se data.py)      t      den sidste færdige halve time
  p     den version, botten bruger    mem    bottens egen hukommelse (skal kunne gemmes som JSON)
Hver strategi har tre versioner. Den første er standard; botten skifter kun ved stærkt bevis (se learn.py).
Handler koster, så alle har en margen: et lille udsving er ikke nok til at skifte mening. En dag er 13 halve timer.
"""
import numpy as np

SECTORS = ["XLK", "XLF", "XLV", "XLE", "XLP", "XLY", "XLI", "XLC", "XLB", "XLU", "XLRE"]
MARKETS = ["SPY", "QQQ", "IWM", "EFA", "EEM", "GLD", "TLT"]
ETFS = sorted({"SPY", "EFA", "IEF", "TLT", "GLD", "DBC", "VNQ", "HYG", "QQQ", "IWM", "EEM", "CPER", "VIXY", *SECTORS})
SECTOR = {s: k for k, l in {
    "tek": "AAPL MSFT NVDA AVGO AMD CRM ORCL CSCO INTC QCOM TXN ADBE IBM", "bank": "JPM BAC GS MS", "kort": "V MA",
    "medicin": "JNJ MRK PFE ABT LLY UNH", "olie": "XOM CVX COP", "hverdag": "PG KO PEP", "butik": "COST WMT TGT HD LOW",
    "forbrug": "MCD SBUX NKE", "industri": "GE CAT BA HON UPS", "medie": "GOOGL META NFLX DIS"}.items() for s in l.split()}
YEAR = 13 * 252


def change(mem, own, weight):
    """Et nyt mål, men kun når listen er en anden end før."""
    own = sorted(own)
    if own == mem.get("own", []):
        return None
    mem["own"] = own
    return {s: weight for s in own}


def keep_top(ranked, held, slots, slack):
    """Behold det, der stadig ligger blandt de bedste `slack`, og fyld op fra toppen."""
    own = [s for s in ranked[:slack] if s in held][:slots]
    return own + [s for s in ranked if s not in own][:slots - len(own)]


def dual_momentum(G, t, p, mem):
    r = {s: G.ret(t, s, p) for s in MARKETS}
    r = {s: v for s, v in r.items() if v == v}
    best, now = max(r, key=r.get), (mem.get("own") or [None])[0]
    if now and r.get(now, -1) > -0.002 and r[best] - r[now] < 0.004:
        return None
    return change(mem, [best] if r[best] > 0.002 else [], 1.0)


def five_baskets(G, t, p, mem):
    own = []
    for s in ("SPY", "EFA", "IEF", "DBC", "VNQ"):
        gap = G.px(t, s) / G.mean(t, s, p) - 1
        if gap > (-0.002 if s in mem.get("own", []) else 0.002):
            own.append(s)
    return change(mem, own, 0.2)


def sector_rotation(G, t, p, mem):
    r = {s: G.ret(t, s, p) for s in SECTORS}
    ranked = sorted((s for s in r if r[s] > 0), key=r.get, reverse=True)
    return change(mem, keep_top(ranked, mem.get("own", []), 3, 5), 1 / 3)


def turn_of_month(G, t, p, mem):
    d = int(G.day[t]) + (G.left(t) == 0)        # dagen, hvor der handles
    m = [k for k, x in enumerate(G.sessions) if x[:7] == G.sessions[d][:7]]
    if m[-1] - d < p or d - m[0] < 3:
        return change(mem, ["SPY"], 1.0)
    left, k = G.left(t), G.ix["SPY"]
    if left == 3 and G.C[t, k] / G.before(t)[k] - 1 > 0.003:
        return change(mem, ["SPY"], 1.0)
    return None if left == 2 else change(mem, [], 1.0)


def overnight(G, t, p, mem):
    left = G.left(t)
    if left != 1:
        return change(mem, [], 1.0)
    up = G.px(t, "SPY") > G.mean(t, "SPY", 130)
    if p != "alle" and (p == "optrend") != up:
        return None
    return change(mem, [max(("SPY", "QQQ", "IWM"), key=lambda s: G.C[t, G.ix[s]] / G.before(t)[G.ix[s]])], 1.0)


def low_volatility(G, t, p, mem):
    d = int(G.day[t]) - 1
    if mem.get("day") != G.sessions[d]:         # de rolige findes én gang om dagen, graferne læses hele dagen
        v = G.DR[d - p + 1:d + 1].std(axis=0)
        v = np.where(G.ok(t) & (v > 0.006), v, np.nan)      # helt døde aktier er som regel ved at blive opkøbt
        mem["day"], mem["calm"] = G.sessions[d], [G.names[k] for k in np.argsort(v)[:40] if v[k] == v[k]]
    r = {s: G.ret(t, s, 65) for s in mem["calm"] if s in G.ix}
    ranked = sorted((s for s in r if r[s] == r[s]), key=r.get, reverse=True)
    return change(mem, keep_top(ranked, mem.get("own", []), 10, 22), 0.1)


def pairs(G, t, p, mem):
    """Finder par i samme branche, der plejer at følges ad. Køber den billige og shorter den dyre, når de skilles."""
    op, day = mem.setdefault("open", []), G.sessions[int(G.day[t])]
    before = [x[:2] for x in op]

    def spread(a, b):
        w = np.log(G.C[t - 129:t + 1, [G.ix[a], G.ix[b]]].astype(float))
        s = w[:, 0] - w[:, 1]
        gap = s[-1] - s.mean()
        return (gap / s.std(), abs(gap)) if s.std() > 0 else (np.nan, 0)
    keep = []
    for a, b, side, age in op:
        z = spread(a, b)[0]
        if z * side < -0.3 and abs(z) < 5 and age < 130:
            keep.append([a, b, side, age + 1])
    if mem.get("day") != day:
        L = {s: np.log(G.C[t - 259:t + 1, G.ix[s]].astype(float)) for s in SECTOR if s in G.ix and np.isfinite(G.C[t - 259:t + 1, G.ix[s]]).all()}
        L = {s: v - v.mean() for s, v in L.items()}
        names = list(L)
        d = sorted((float(((L[a] - L[b]) ** 2).sum()), a, b) for k, a in enumerate(names) for b in names[k + 1:] if SECTOR[a] == SECTOR[b])
        mem["pairs"], mem["day"] = [[a, b] for _, a, b in d[:25]], day
    busy = {s for x in keep for s in x[:2]}
    for a, b in mem["pairs"]:
        if len(keep) >= 5:
            break
        if a in busy or b in busy or [a, b] in before:
            continue
        z, gap = spread(a, b)
        if p <= abs(z) < 4 and gap > 0.008:       # skal kunne betale for fire handler
            keep.append([a, b, -1 if z > 0 else 1, 0])      # 1: køb a, short b
            busy |= {a, b}
    mem["open"] = keep
    if [x[:2] for x in keep] == before:
        return None
    out = {}
    for a, b, side, _ in keep:
        out[a], out[b] = 0.2 * side, -0.2 * side
    return out


def volatility_control(G, t, p, mem):
    w = round(float(min(1.5, p / max(G.R[t - 38:t + 1, G.ix["SPY"]].std() * YEAR ** 0.5, 0.01))), 2)
    if abs(w - mem.get("w", 0)) < 0.15:
        return None
    mem["w"] = w
    return {"SPY": w}


def risk_parity(G, t, p, mem):
    names = ["SPY", "TLT", "IEF", "GLD", "DBC"]
    inv = 1 / np.maximum(G.R[t - p + 1:t + 1][:, [G.ix[s] for s in names]].std(axis=0), 1e-5)
    w = {s: round(float(x), 3) for s, x in zip(names, inv / inv.sum())}
    old = mem.get("w")
    if old and max(abs(w[s] - old[s]) for s in names) < 0.05:
        return None
    mem["w"] = w
    return w


def news_shock(G, t, p, mem):
    """Et stort spring op på høj volumen betyder, at der er kommet godt nyt. Kursen plejer at drive videre."""
    top, day = mem.setdefault("top", {}), G.sessions[int(G.day[t])]     # {aktie: [højeste kurs, alder]}
    if mem.get("day") != day:
        mem["day"], mem["done"] = day, []
    for s in list(top):
        x = G.px(t, s)
        top[s] = [max(top[s][0], x), top[s][1] + 1]
        if x < top[s][0] * (1 - p) or top[s][1] >= 130:
            top.pop(s)
            mem["done"].append(s)
    if len(top) < 10 and G.left(t) >= 1:
        past = G.same_time(t, 20)
        with np.errstate(invalid="ignore", divide="ignore"):
            vol = G.cumV[t] / G.cumV[past].mean(axis=0)
            hit = G.ok(t) & (G.open[t] / G.before(t) >= 1.04) & (G.C[t] > G.open[t]) & (G.C[t] > G.vwap[t]) & (vol >= 2.5)
        new = [G.names[k] for k in sorted(np.flatnonzero(hit), key=lambda k: -vol[k])]
        for s in [s for s in new if s not in top and s not in mem["done"]][:10 - len(top)]:
            top[s] = [G.px(t, s), 0]
    return change(mem, top, 0.1)


def same_time(G, t, p, mem):
    """Nogle aktier plejer at stige på samme tid af dagen. Køber dem lige før og sælger lige efter."""
    if G.left(t) < 1:
        return change(mem, [], 0.1)
    r = G.R[G.same_time(t, p, 1)]
    if len(r) < p - 2:
        return None
    m, sd = r.mean(axis=0), r.std(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        score = m / sd * len(r) ** 0.5
        hit = G.ok(t) & (m > 0.003) & (score > 3)       # skal være over det dobbelte af, hvad handlen koster
    return change(mem, [G.names[k] for k in sorted(np.flatnonzero(hit), key=lambda k: -score[k])[:10]], 0.1)


def buy_fear(G, t, p, mem):
    fear = G.px(t, "VIXY") / G.mean(t, "VIXY", 65)
    if mem.get("own"):
        mem["age"] += 1
        return change(mem, [], 1.0) if fear < 1 or mem["age"] >= 65 else None
    if fear >= p:
        mem["age"] = 0
        return change(mem, ["SPY"], 1.0)
    return None


def economist(G, t, p, mem):
    def rising(a, b):
        r = G.C[t - 64:t + 1, G.ix[a]] / (G.C[t - 64:t + 1, G.ix[b]] if b else 1)
        return bool(r[-1] > r.mean())
    ch = [["Usikre lån klarer sig bedre end sikre", rising("HYG", "IEF")], ["Folk køber mere end det nødvendige", rising("XLY", "XLP")],
          ["Små firmaer følger med de store", rising("IWM", "SPY")], ["Kobber stiger mere end guld", rising("CPER", "GLD")], ["Aktiemarkedet stiger", rising("SPY", None)]]
    n = sum(b for _, b in ch)
    want = "god" if n >= p else "blandet" if n == p - 1 else "dårlig"
    mem["checks"], mem["same"] = ch, mem.get("same", 0) + 1 if want == mem.get("want") else 1
    mem["want"] = want
    if want == mem.get("state") or mem["same"] < 3 and mem.get("state"):     # tre ens svar i træk, før den skifter mening
        return None
    mem["state"] = want
    return {"god": {"SPY": 1.0}, "blandet": {"SPY": 0.5, "IEF": 0.5}, "dårlig": {"IEF": 1.0}}[want]


def anti_lottery(G, t, p, mem):
    """Aktier med vilde spring bliver købt som lodsedler og er for dyre bagefter."""
    d = int(G.day[t]) - 1
    if mem.get("day") != G.sessions[d]:
        r = np.sort(G.DR[d - 20:d + 1], axis=0)[-5:].mean(axis=0)
        score = np.where(G.ok(t) & np.isfinite(r), r, -np.inf)
        mem["day"], mem["wild"] = G.sessions[d], [G.names[k] for k in np.argsort(-score)[:30] if score[k] > -np.inf]
    held = [s for s in mem.get("own", []) if s in G.ix and G.px(t, s) < G.mean(t, s, 26) * 1.01]
    new = [s for s in mem["wild"] if s in G.ix and s not in held and G.px(t, s) < G.mean(t, s, 26) * 0.98 and G.px(t, s) < G.vwap[t, G.ix[s]]]
    own = change(mem, (held + new)[:p], -0.4 / p)
    if own is None and mem.get("spy"):
        return None
    mem["spy"] = True
    return {"SPY": 1.0, **(own or {})}


def winter(G, t, p, mem):
    m = int(G.sessions[int(G.day[t]) + (G.left(t) == 0)][5:7])
    gap = G.px(t, p) / G.mean(t, p, 130) - 1
    cold = (m >= 11 or m <= 4) and gap > (-0.006 if mem.get("own") == [p] else 0.0)
    return change(mem, [p if cold else "IEF"], 1.0)


class Bot:
    def __init__(self, id, name, fn, versions, idea, how, exits, text):
        self.id, self.name, self.decide, self.versions = id, name, fn, versions
        self.idea, self.how, self.exits, self.text = idea, how, exits, text


# text: sådan kaldes versionerne i rapporten
BOTS = {b.id: b for b in [
    Bot("dobbelt", "Dobbelt momentum", dual_momentum, (65, 26, 130), "Ej det marked, der har klaret sig bedst. Falder de alle, så ej ingenting.",
        "Sammenligner graferne for 7 markeder: USA, teknologi, små firmaer, verden, nye lande, guld og obligationer.", "Skifter, så snart et andet marked er klart stærkere.", ("5 dages graf", "2 dages graf", "10 dages graf")),
    Bot("kurve", "De fem kurve", five_baskets, (130, 65, 195), "Fordel pengene på fem slags værdier, og ej kun dem i optrend.",
        "USA, verden, obligationer, råvarer og ejendomme får 20 % hver, når kursen ligger over sit snit.", "Sælger en kurv, så snart den falder under snittet.", ("10 dages snit", "5 dages snit", "15 dages snit")),
    Bot("sektor", "Sektorhopperen", sector_rotation, (65, 26, 130), "Stærke brancher bliver ofte ved med at være stærke.",
        "Ejer de 3 stærkeste af 11 brancher, men kun hvis de stiger.", "Skifter en branche ud, når den ryger ud af top 5.", ("5 dages graf", "2 dages graf", "10 dages graf")),
    Bot("maaned", "Månedsskiftet", turn_of_month, (1, 2, 4), "De store fonde køber på faste tidspunkter: omkring månedsskiftet og sidst på dagen.",
        "Ejer S&P 500 omkring månedsskiftet. Ellers køber den kun den sidste time på dage, der er gået godt.", "Sælger igen kort før lukketid.", ("1 dag før", "2 dage før", "4 dage før")),
    Bot("nat", "Natteravnen", overnight, ("alle", "optrend", "nedtrend"), "En stor del af stigningerne sker, mens børsen er lukket.",
        "Køber dagens stærkeste af S&P 500, Nasdaq og små firmaer sidst på dagen.", "Sælger, når børsen åbner næste dag.", ("alle nætter", "kun i optrend", "kun i nedtrend")),
    Bot("kedelig", "Den kedelige", low_volatility, (252, 126, 63), "Rolige aktier giver mere for risikoen end vilde aktier.",
        "Finder hver dag de 40 roligste aktier i hele markedet og ejer de 10 med den bedste graf.", "Sælger, når en aktie ikke længere er i den bedste halvdel.", ("12 måneders udsving", "6 måneders udsving", "3 måneders udsving")),
    Bot("par", "Parhandleren", pairs, (2.0, 1.5, 2.5), "To ens firmaer, der skilles, finder ofte sammen igen.",
        "Køber den billige og shorter den dyre, når to grafer i samme branche er langt fra hinanden.", "Lukker, når de mødes, eller efter 10 dage.", ("afstand 2,0", "afstand 1,5", "afstand 2,5")),
    Bot("svingning", "Bremseklodsen", volatility_control, (0.15, 0.12, 0.18), "Invester meget, når markedet er roligt, og lidt, når det er uroligt.",
        "Måler uroen i S&P 500 de sidste 3 dage og sigter efter et udsving på 15 % om året. Låner op til 50 %, når der er ro.", "Skruer op og ned, så snart uroen ændrer sig.", ("15 % udsving", "12 % udsving", "18 % udsving")),
    Bot("risiko", "Ligevægten", risk_parity, (130, 260, 65), "Lad ingen enkelt slags værdi bestemme det hele.",
        "Deler risikoen mellem aktier, lange og korte obligationer, guld og råvarer.", "Justerer, når fordelingen er blevet skæv.", ("10 dages udsving", "20 dages udsving", "5 dages udsving")),
    Bot("nyhed", "Nyhedsjægeren", news_shock, (0.06, 0.03, 0.10), "Kursen reagerer for langsomt på store gode nyheder.",
        "Holder øje med hele markedet. Køber aktier, der åbner mindst 4 % højere på 2,5 gange normal volumen og bliver ved med at stige.", "Sælger, når kursen er faldet fra toppen, eller efter 10 dage.", ("stop ved 6 % fald", "stop ved 3 % fald", "stop ved 10 % fald")),
    Bot("aarstid", "Årstidsbotten", same_time, (20, 15, 10), "Nogle aktier stiger på samme tid af dagen, dag efter dag.",
        "Leder i hele markedet efter aktier, der plejer at stige den næste halve time.", "Sælger en halv time efter og leder videre.", ("20 dages mønster", "15 dages mønster", "10 dages mønster")),
    Bot("frygt", "Frygtkøberen", buy_fear, (1.08, 1.05, 1.12), "Når alle er bange, er aktier ofte for billige.",
        "Køber S&P 500, når frygten (fonden VIXY) springer mindst 8 % over sit 5-dages snit.", "Sælger, når frygten er under snittet igen, eller efter 5 dage.", ("8 % spring", "5 % spring", "12 % spring")),
    Bot("oekonom", "Økonomen", economist, (4, 3, 5), "Aktier klarer sig bedst, når markedet tror på økonomien.",
        "Læser fem grafer: lån, forbrug, små firmaer, kobber mod guld og aktiemarkedet. Ejer aktier, når mindst 4 af 5 er gode.", "Flytter over i obligationer, når troen forsvinder.", ("4 af 5 tjek", "3 af 5 tjek", "5 af 5 tjek")),
    Bot("lotteri", "Anti-lotteriet", anti_lottery, (5, 10, 3), "Aktier med vilde spring købes som lodsedler og er for dyre.",
        "Ejer S&P 500 og shorter op til 5 af de 30 vildeste aktier for 40 % af formuen, når deres graf knækker nedad.", "Lukker en short, når aktien stiger igen.", ("5 aktier", "10 aktier", "3 aktier")),
    Bot("vinter", "Vinterbotten", winter, ("SPY", "QQQ", "XLI"), "Aktier har historisk klaret sig bedst fra november til april.",
        "Ejer S&P 500 om vinteren, så længe kursen er over sit 10-dages snit.", "Skifter til obligationer, når kursen falder under snittet, og fra maj til oktober.", ("S&P 500", "Nasdaq", "industri")),
]}
