"""Kører de 15 bots. Kaldes cirka hver time, mens børsen er åben.

Regnskaberne er virtuelle: hver bot har 10.000 USD i falske penge og handler til de rigtige kurser.
Første gang hver dag tager botterne deres beslutninger ud fra gårsdagens færdige kurser, præcis som i testen.
De andre gange opdateres kun værdierne. Natteravnen køber desuden sidst på dagen.

python bots/run.py --check   tjekker kun, at der kan hentes kurser
"""
import json
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import fred
from alpaca import Alpaca
from book import START, Book
from data import DATA, D, lists
from strategies import BOTS, ETFS, SECTOR

CALM, LATE = 10, 300    # minutter efter åbning: tidligst beslutning, og tidligst natkøb


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=float))


def adjust(book, d):
    """Aktiesplit og udbytte: kurserne bliver regnet om bagud, så antallet skal følge med."""
    for s, p in book.pos.items():
        if p.get("mark") and s in d.ix and p["mark"][0] in d.dates:
            now = d.C[d.dates.index(p["mark"][0]), d.ix[s]]
            if now == now and now > 0:
                f = p["mark"][1] / now
                p["qty"], p["avg"] = p["qty"] * f, p["avg"] / f
        if s in d.ix:
            p["mark"] = [d.dates[-1], float(d.C[-1, d.ix[s]])]


def decide(bot, st, d, version):
    """Gennemgår alle dage siden sidst, så et månedsskifte aldrig bliver glemt. Returnerer nyt mål eller None."""
    last, target = len(d.dates) - 1, None
    first = st["seen"] is None
    start = last if first else next((i for i, x in enumerate(d.dates) if x > st["seen"]), last + 1)
    for i in range(start, last + 1):
        change = d.month_end(i) and st["version"] != version
        if change:
            st["version"] = version
        t = bot.decide(d, i, bot.versions[st["version"]], st["mem"], first or change)
        target = t if t is not None else target
        first = False
    st["seen"] = d.dates[-1]
    return target


def main():
    api = Alpaca("ALPACA_A_KEY", "ALPACA_A_SECRET")
    if "--check" in sys.argv:
        print("Kurser:", api.today(["SPY"]), "næste handelsdage:", api.calendar(7))
        return
    ny = datetime.now(ZoneInfo("America/New_York"))
    today, minutes = ny.strftime("%Y-%m-%d"), (ny.hour - 9) * 60 + ny.minute - 30
    if not api.clock()["is_open"] or minutes < CALM:
        print("Børsen er lukket eller lige åbnet. Der sker ingenting.")
        return
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    state = load("state.json", {"season": 3, "start": None, "decided": None, "bots": {}})
    versions, trades, history = load("versions.json", {"bots": {}})["bots"], load("trades.json", []), load("history.json", [])
    for k in [*BOTS, "SPY"]:
        state["bots"].setdefault(k, {"cash": START, "pos": {}, "mem": {}, "seen": None, "version": versions.get(k, {}).get("now", 0), "paid": today})
    books = {k: Book(st["cash"], st["pos"]) for k, st in state["bots"].items()}
    targets, marks = {}, {}

    if state["decided"] != today:
        pool = lists(api, 2017, ny.year)
        names = sorted(set(ETFS) | set(SECTOR) | set(pool[str(ny.year)]) | {s for b in books.values() for s in b.pos})
        d = D(api.daily_bars(names, "2016-01-04"), {today[:4]: pool[today[:4]], **pool}, {s: fred.fetch(s) for s in fred.LAG}, api.calendar(30))
        assert d.date(len(d.dates)) == today, f"Næste handelsdag skulle være {today}"
        marks = {s: [d.dates[-1], float(d.C[-1, k])] for s, k in d.ix.items()}
        for k, st in state["bots"].items():
            adjust(books[k], d)
            if k == "SPY":
                t = {"SPY": 1.0} if st["seen"] is None else None
                st["seen"] = d.dates[-1]
            else:
                try:
                    t = decide(BOTS[k], st, d, versions.get(k, {}).get("now", 0))
                except Exception as e:      # én bots fejl må ikke stoppe de andre
                    print(f"{BOTS[k].name} fejlede og beholder sine aktier: {type(e).__name__} {e}")
                    continue
            if k == "nat":
                st["mem"]["tonight"], t = t, {}
            if t is not None:
                targets[k] = t
        state["decided"] = today
    if minutes >= LATE and state["bots"]["nat"]["mem"].get("tonight"):
        targets["nat"] = state["bots"]["nat"]["mem"].pop("tonight")

    need = sorted({"SPY"} | {s for b in books.values() for s in b.pos} | {s for t in targets.values() for s in t})
    quote = {s: q["c"] for s, q in api.today(need).items() if q["d"] == today}
    if "SPY" not in quote:
        raise SystemExit("Ingen kurs for S&P 500 i dag. Prøver igen næste time.")
    state["start"] = state["start"] or {"date": today, "time": now}

    for k, book in books.items():
        st = state["bots"][k]
        px = {s: quote.get(s, p.get("mark", [0, p["avg"]])[1]) for s, p in book.pos.items()}
        days = (datetime.fromisoformat(today) - datetime.fromisoformat(st["paid"])).days
        if days:
            book.interest(px, days)
            st["paid"] = today
        if k in targets:
            done = book.rebalance(targets[k], {**{s: quote.get(s) for s in targets[k]}, **px}, ETFS, today, marks)
            missing = [s for s in targets[k] if s not in quote]
            print(f"{BOTS[k].name if k in BOTS else 'S&P 500'}: {[(t['s'], t['qty']) for t in done]}", f"mangler kurs: {missing}" if missing else "")
            if k in BOTS:
                trades += [{"bot": k, "time": now, **t} for t in done]
        px = {s: quote.get(s, px.get(s, p["avg"])) for s, p in book.pos.items()}
        st["cash"], st["pos"] = book.cash, book.pos
        st["equity"], st["gross"] = round(book.equity(px), 2), round(book.gross(px) / max(book.equity(px), 1), 3)
        for s, p in book.pos.items():
            p["px"] = round(px[s], 2)
    state["time"] = now

    day = {"d": today, "time": now, "eq": {k: st["equity"] for k, st in state["bots"].items()}}
    history = [h for h in history if h["d"] != today] + [day]
    save("state.json", state)
    save("trades.json", trades[-3000:])
    save("history.json", history)
    best = sorted(BOTS, key=lambda k: -state["bots"][k]["equity"])
    print("Stilling:", ", ".join(f"{BOTS[k].name} {state['bots'][k]['equity']:.0f}" for k in best), f"| S&P 500 {state['bots']['SPY']['equity']:.0f}")


if __name__ == "__main__":
    main()
