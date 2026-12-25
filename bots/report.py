"""Ugerapport fra hver bot: hvordan gik det, hvilke fejl lavede den, hvad har den lært,
og hvad gør den anderledes. Alt er regnet ud fra data. Hver ændring, der loves her, er allerede slået til i koden."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
load = lambda n, d: json.loads((DATA / n).read_text()) if (DATA / n).exists() else d
num = lambda v, n=1: f"{v:.{n}f}".replace(".", ",")
pct = lambda v, n=1: ("+" if v > 0 else "") + num(100 * v, n) + " %"
NAMES = {"A": "Trendjægeren", "B": "Vendejægeren"}


def join(xs):
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " og " + xs[-1]


def mistakes(week):
    """Obduktion af ugens tab. Hver type fejl nævnes én gang med de aktier, det gik ud over."""
    kinds = {}
    for t in week:
        if t["ret"] >= 0:
            continue
        if t["r"] < -1.3:
            k = "Kursen sprang forbi mit stop, så tabet blev større end ventet"
        elif t.get("best_r", 0) >= 1:
            k = "Jeg var godt i plus, men gav hele gevinsten tilbage"
        elif t["days"] <= 3:
            k = "Jeg købte for tidligt. Signalet holdt højst 3 dage"
        elif t.get("level") != "medvind":
            k = "Jeg købte, mens økonomien ikke gav medvind"
        else:
            k = "Signalet så rigtigt ud, men bevægelsen kom aldrig"
        kinds.setdefault(k, []).append(f"{t['symbol']}{' (short)' if t.get('side') == 'short' else ''} {pct(t['ret'])}")
    return [f"{k}: {join(v)}." for k, v in sorted(kinds.items(), key=lambda x: -len(x[1]))]


def season1(k, history):
    """Fejlen fra den gamle strategi: købe en aktie tilbage, kort efter den var solgt."""
    sold, again, n = set(), [], 0
    for h in history:
        if h.get("season", 1) >= 2 or k not in h["bots"]:
            continue
        have = set(h["bots"][k]["positions"])
        for t in h["bots"][k]["trades"]:
            n += 1
            side, _, s = t.split()
            if side == "KØB" and s in sold and s not in have:
                again.append(s)
            if side == "SÆLG":
                sold.add(s)
    return [f"I sæson 1 handlede min gamle strategi {n} gange på 9 dage og købte {join(sorted(set(again)))} tilbage, kort efter den havde solgt."] if again else []


def write(k, L, prev, trades, history, state, since):
    me = L["bots"][k]
    long, short = me["long"], me["short"]
    sig = long["signals"] + (short["signals"] if short["ok"] else [])
    own = [t for t in trades if t["bot"] == k]
    week = [t for t in own if t["out"] > since]
    hist = [h for h in history if h.get("season", 1) >= 2 and k in h["bots"]]
    r = {"went": [], "mistakes": [], "learned": [], "plan": []}

    if hist:
        base = state["bots"][k]["start_equity"]
        before = [h for h in hist if h["time"][:10] <= since]
        now, was = hist[-1]["bots"][k]["equity"], before[-1]["bots"][k]["equity"] if before else base
        r["went"].append(f"{pct(now / was - 1, 2)} siden sidste rapport og {pct(now / base - 1, 2)} i hele sæsonen.")
        spy = hist[-1]["spy"] / state["start"]["spy"] - 1
        r["went"].append(f"S&P 500 har givet {pct(spy, 2)} i hele sæsonen, så jeg er {'foran' if now / base - 1 > spy else 'bagud'}.")
        r["went"].append(f"{len(week)} {'afsluttet handel' if len(week) == 1 else 'afsluttede handler'}, heraf {sum(t['ret'] > 0 for t in week)} med gevinst." if week else "Ingen afsluttede handler siden sidst.")
        r["mistakes"] = mistakes(week) or ["Ingen handler endte med tab siden sidst." if week else "Jeg har ikke lukket nogen handler siden sidst, så der er ingen nye fejl."]
    else:
        r["went"].append(f"Jeg har ikke handlet i sæson 2 endnu. Jeg har øvet mig på {long['n'] + short['n']} afsluttede eksempler fra de sidste to år.")
        r["mistakes"].append("Ingen handler i sæson 2 endnu, så ingen nye fejl.")
        r["mistakes"] += season1(k, history)

    good, bad, off = ([s for s in sig if t(s)] for t in (lambda s: s["weight"] > 1, lambda s: s["weight"] == 0.5, lambda s: s["weight"] == 0))
    show = lambda s: f"{s['signal']} ({num(s['r'], 2)} R over {s['n']} gange)"
    r["learned"].append(f"Mine køb har i snit givet {num(long['base_r'], 2)} R, og mine short har givet {num(short['base_r'], 2)} R. 1 R er afstanden ned til stoppet.")
    if good:
        r["learned"].append("Virker klart bedre end resten: " + join(map(show, good)) + ".")
    if bad or off:
        r["learned"].append("Virker klart dårligere end resten: " + join(map(show, bad + off)) + ".")
    if not good and not bad and not off:
        big = [s for s in sig if s["n"] >= 40]
        r["learned"].append("Ingen af mine signaler er bevist bedre eller dårligere end de andre." + (f" Bedst lige nu er {show(big[0])}, og svagest er {show(big[-1])}, men det kan være tilfældigt." if len(big) > 1 else ""))
    if me["level_n"] >= 40 and me["level"] != "medvind":
        r["learned"].append(f"I det nuværende marked ({me['level']}) har jeg givet {num(me['level_r'], 2)} R i snit.")

    if off:
        r["plan"].append("Jeg køber ikke længere på " + join(s["signal"] for s in off) + ", før det virker igen.")
    if bad:
        r["plan"].append("Jeg lægger halv vægt på " + join(s["signal"] for s in bad) + ".")
    if good:
        r["plan"].append("Jeg vælger først aktier med " + join(s["signal"] for s in good) + ".")
    if not short["ok"]:
        r["plan"].append("Jeg shorter ikke lige nu. Det har tabt penge i snit de sidste to år. Jeg begynder, når det vender.")
    if not long["ok"]:
        r["plan"].append("Jeg køber ikke op lige nu. Mine køb har tabt penge i snit de sidste to år.")
    if me["quarantine"]:
        r["plan"].append("Jeg køber ikke " + join(f"{s} ({q['left']} handelsdage endnu)" for s, q in me["quarantine"].items()) + ", fordi jeg har tabt på dem to gange i træk.")
    if me["brake"]:
        r["plan"].append(f"Økonomien er {me['level']}, og det plejer ikke at passe mine køb. " + ("Jeg har højst 60 % af formuen i køb." if me["level"] == "modvind" else "Jeg gør hvert køb 15 % mindre."))
    if not good and not bad and not off:
        r["plan"].append("Jeg ændrer ikke vægten af mine signaler nu. Når jeg har ændret kurs uden sikkert bevis, er det gået dårligere i testen.")

    if prev:
        old = {s["signal"]: s["weight"] for s in prev.get("signals", [])}
        ch = [f"{s['signal']} fra {num(old[s['signal']])} til {num(s['weight'])}" for s in sig if s["signal"] in old and old[s["signal"]] != s["weight"]]
        r["changed"] = "Ændret vægt siden sidst: " + join(ch) + "." if ch else "Ingen ændringer i vægtene siden sidst."
    if len(own) >= 30 and hist and hist[-1]["bots"][k]["equity"] / state["bots"][k]["start_equity"] < hist[-1]["spy"] / state["start"]["spy"] - 0.05:
        r["ask"] = f"Jeg er mere end 5 procentpoint bag S&P 500 efter {len(own)} handler. Min egen læring er ikke nok, så grundstrategien bør laves om."
    r["signals"] = [{q: s[q] for q in ("signal", "weight")} for s in sig]
    return r


def main():
    L, reports = load("learning.json", None), load("reports.json", [])
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    reports = [r for r in reports if r["date"] != today]
    if not L:
        return
    prev = reports[-1] if reports else None
    since = prev["date"] if prev else (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
    args = load("trades.json", []), load("history.json", []), load("state.json", {}), since
    reports.append({"date": today, "macro": L["macro"], "bots": {k: write(k, L, prev["bots"][k] if prev else None, *args) for k in NAMES}})
    (DATA / "reports.json").write_text(json.dumps(reports[-60:], ensure_ascii=False, indent=1))
    for k in NAMES:
        print(NAMES[k], json.dumps({q: v for q, v in reports[-1]["bots"][k].items() if q != "signals"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
