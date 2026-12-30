"""Ugerapport fra hver bot: hvordan gik det, hvad gik galt, hvad har den lært, og hvad gør den nu.
Alt er regnet ud fra data. Lover en bot at skifte version, sker det automatisk ved næste månedsskifte.
Skriver også meta.json med beskrivelsen af hver bot til dashboardet."""
import json
from datetime import datetime, timezone

from book import START
from data import DATA
from learn import PROOF
from strategies import BOTS

load = lambda n, d: json.loads((DATA / n).read_text()) if (DATA / n).exists() else d
num = lambda v, n=1: f"{v:.{n}f}".replace(".", ",")
pct = lambda v, n=1: ("+" if round(100 * v, n) > 0 else "") + num(100 * v, n) + " %"


def join(xs):
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " og " + xs[-1]


def write(k, bot, state, history, trades, ver, test, since):
    st, r = state["bots"].get(k), {}
    if history and st:
        eq = {x: b["equity"] for x, b in state["bots"].items()}
        rank = sorted(BOTS, key=lambda x: -eq[x]).index(k) + 1
        old = [h for h in history if h["d"] <= since]
        was = old[-1]["eq"][k] if old else START
        r["went"] = f"Nummer {rank} af {len(BOTS)}. " + (f"{pct(eq[k] / was - 1, 2)} siden sidste rapport og " if old else "") + f"{pct(eq[k] / START - 1, 2)} i alt. S&P 500 har givet {pct(eq['SPY'] / START - 1, 2)}."
        lost = {}
        for t in trades:
            if t["bot"] == k and t["time"][:10] > since and "pnl" in t:
                lost[t["s"]] = lost.get(t["s"], 0) + t["pnl"]
        for s, p in st["pos"].items():
            lost[s] = lost.get(s, 0) + p["qty"] * (p.get("px", p["avg"]) - p["avg"])
        bad = sorted((v, s) for s, v in lost.items() if v < -0.0005 * START)[:3]
        r["wrong"] = "Tabte mest på " + join(f"{s} ({num(v, 0)} USD)" for v, s in bad) + "." if bad else "Ingen større tab."
    else:
        r["went"] = "Jeg har ikke handlet endnu."
        r["wrong"] = "Ingen fejl endnu."
    now, cmp_ = ver["now"], ver["compare"]
    using = st["version"] if st else now
    best = max(range(3), key=lambda x: cmp_[x]["year"])
    name = lambda x: f"»{bot.text[x]}«"
    if best == using:
        r["learned"] = f"Min version {name(using)} har været den bedste af mine tre de sidste to år med {pct(cmp_[using]['year'])} om året."
    else:
        r["learned"] = f"Version {name(best)} har givet {pct(cmp_[best]['year'])} om året de sidste to år mod {pct(cmp_[using]['year'])} for min egen, {name(using)}."
        if now != best:
            r["learned"] += " Forskellen er for usikker til at stole på."
    r["plan"] = f"Jeg skifter til {name(now)} ved næste månedsskifte." if now != using else f"Jeg bliver ved med {name(using)}."
    if test["total"] < 0:
        r["plan"] += " Pas på: jeg tabte penge i testen på fortiden."
    return r


def main():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    reports = [x for x in load("reports.json", []) if x["date"] != today]
    since = reports[-1]["date"] if reports else "2000-01-01"
    ver, test = load("versions.json", {})["bots"], load("backtest.json", {})["stats"]
    args = load("state.json", {"bots": {}}), load("history.json", []), load("trades.json", [])
    reports.append({"date": today, "bots": {k: write(k, b, *args, ver[k], test[k], since) for k, b in BOTS.items()}})
    (DATA / "reports.json").write_text(json.dumps(reports[-30:], ensure_ascii=False, indent=1))
    (DATA / "meta.json").write_text(json.dumps([{"id": b.id, "name": b.name, "idea": b.idea, "how": b.how, "exits": b.exits, "text": b.text} for b in BOTS.values()], ensure_ascii=False, indent=1))
    for k, b in BOTS.items():
        print(b.name, "|", " | ".join(reports[-1]["bots"][k].values()))


if __name__ == "__main__":
    main()
