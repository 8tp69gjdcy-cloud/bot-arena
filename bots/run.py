"""Kører de 15 bots hele børsdagen. Efter hver halve time læser de graferne og vælger selv, om de vil handle.

Regnskaberne er virtuelle: hver bot har 10.000 USD i falske penge og handler til de rigtige kurser.
Gratis kurser er 15 minutter forsinkede. Beslutninger og handler bruger samme forsinkede ur, så ingen kender fremtiden.

python bots/run.py --check   prøver det hele på seneste handelsdag uden at gemme noget
"""
import json
import os
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone

import numpy as np

import scan
from alpaca import Alpaca
from book import START, Book
from data import DATA, HISTORY, NY, STEP, Charts, bar_times, live_names
from strategies import BOTS, ETFS, SECTOR

SEASON = 4
DELAY = timedelta(minutes=16)
WARM = 260                              # handelsdage med dagskurser
LIMIT = 5.3 * 3600                      # så længe må én kørsel vare; den næste tager over


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=float))


def utc():
    return datetime.now(timezone.utc)


def publish():
    """Gemmer resultaterne på GitHub, så dashboardet følger med."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    git = lambda *a: subprocess.run(["git", *a], cwd=DATA, capture_output=True, text=True)
    git("add", ".")
    if git("diff", "--cached", "--quiet").returncode:
        git("commit", "-m", "Nye resultater")
        for _ in range(3):
            git("pull", "--rebase")
            r = git("push")
            if not r.returncode:
                return
        print("Kunne ikke gemme på GitHub:", r.stderr[-300:], flush=True)


class Day:
    """Alt, der hentes én gang om dagen: hvilke aktier der kan handles, og deres grafer indtil i går."""

    def __init__(self, api, sessions, k, held):
        self.api, self.today = api, sessions[k]["date"]
        cut = max(0, k - WARM)
        self.sessions, self.k = sessions[cut:], k - cut
        names = sorted(set(ETFS) | set(SECTOR) | set(scan.stocks(api)) | held)
        _, C, V = api.daily(names, [s["date"] for s in self.sessions[:self.k]])
        use = live_names(names, C[-90:], V[-90:], held)
        self.names, self.C, self.V = [names[i] for i in use], C[:, use], V[:, use]
        self.first = self.k - HISTORY
        t = [x for x in bar_times(self.sessions[:self.k + 1]) if x[1] >= self.first]
        self.keys = [x[0] for x in t]
        self.old = sum(x[1] < self.k for x in t)
        self.bars = [np.full((len(t), len(use)), np.nan, np.float32) for _ in range(3)]
        for M, P in zip(self.bars, api.half_hours(self.names, self.keys[:self.old])):
            M[:self.old] = P
        self.have = self.old
        self.day = self.sessions[self.k - 1]["date"]
        self.marks = {s: [self.day, float(c)] for s, c in zip(self.names, C[-1, use]) if c == c}
        print(f"{self.today}: følger {len(self.names)} aktier og fonde", flush=True)

    def closed(self):
        """Antal færdige halve timer lige nu, på det forsinkede ur."""
        now = utc() - DELAY
        return sum(datetime.fromisoformat(x + "+00:00") + STEP <= now for x in self.keys)

    def charts(self, n):
        if n > self.have:           # kun det nye hentes
            for M, P in zip(self.bars, self.api.half_hours(self.names, self.keys[self.have:n])):
                M[self.have:n] = P
            self.have = n
        return Charts(self.names, self.sessions, self.first, (self.C, self.V), [M[:n] for M in self.bars])

    def adjust(self, book):
        """Aktiesplit og udbytte: kurserne bliver regnet om bagud, så antallet skal følge med."""
        dates = [s["date"] for s in self.sessions[:self.k]]
        for s, p in book.pos.items():
            if s not in self.marks:
                continue
            if p.get("mark") and p["mark"][0] in dates:
                now = float(self.C[dates.index(p["mark"][0]), self.names.index(s)])
                if now > 0:
                    f = p["mark"][1] / now
                    if abs(f - 1) > 1e-5:
                        p["qty"], p["avg"] = p["qty"] * f, p["avg"] / f
            p["mark"] = self.marks[s]


def fresh(versions, today):
    return {"season": SEASON, "start": None, "bots": {k: {"cash": START, "pos": {}, "mem": {}, "seen": None, "version": versions.get(k, {}).get("now", 0), "paid": today, "day": None}
                                                      for k in [*BOTS, "SPY"]}}


def step(api, day, n):
    """Én runde: læs graferne, lad alle beslutte sig, handl, og gem. Returnerer False, hvis kurserne ikke er klar."""
    today = day.today
    versions, trades, history = load("versions.json", {"bots": {}})["bots"], load("trades.json", []), load("history.json", [])
    state = load("state.json", None)
    if not state or state["season"] != SEASON:
        state, trades, history = fresh(versions, today), [], []
    G, targets = day.charts(n), {}
    if not np.isfinite(day.bars[1][n - 1, G.ix["SPY"]]):
        return False
    books = {k: Book(st["cash"], st["pos"]) for k, st in state["bots"].items()}
    for k, st in state["bots"].items():
        if st["day"] != today:
            day.adjust(books[k])
            st["day"], st["version"] = today, versions.get(k, {}).get("now", 0)
        new = [t for t in range(n) if st["seen"] and G.times[t] > st["seen"]] if st["seen"] else [n - 1]
        if k == "SPY":
            if st["seen"] is None:
                targets[k] = {"SPY": 1.0}
        else:
            try:
                for t in new:       # er en runde gået tabt, indhentes den her
                    x = BOTS[k].decide(G, t, BOTS[k].versions[st["version"]], st["mem"])
                    if x is not None:
                        targets[k] = x
            except Exception:       # én bots fejl må ikke stoppe de andre
                print(f"{BOTS[k].name} fejlede og beholder sine aktier:", traceback.format_exc()[-600:])
                targets.pop(k, None)
        st["seen"] = G.times[n - 1]

    need = sorted({"SPY"} | {s for b in books.values() for s in b.pos} | {s for x in targets.values() for s in x})
    quote = {s: q["c"] for s, q in api.today(need).items() if q["d"] == today}
    if "SPY" not in quote:
        return False
    now = utc().strftime("%Y-%m-%dT%H:%MZ")
    state["start"] = state["start"] or {"date": today, "time": now}
    for k, book in books.items():
        st = state["bots"][k]
        px = {s: quote.get(s) or (G.px(n - 1, s) if s in G.ix else p["avg"]) for s, p in book.pos.items()}
        days = (datetime.fromisoformat(today) - datetime.fromisoformat(st["paid"])).days
        if days:
            book.interest(px, days)
            st["paid"] = today
        if k in targets:
            done = book.rebalance(targets[k], {**{s: quote.get(s) for s in targets[k]}, **px}, ETFS, today, day.marks)
            if done and k in BOTS:
                print(f"{BOTS[k].name}: {[(x['s'], x['qty']) for x in done]}")
                trades += [{"bot": k, "time": now, **x} for x in done]
        px = {s: quote.get(s) or px.get(s, p["avg"]) for s, p in book.pos.items()}
        st["cash"], st["pos"] = book.cash, book.pos
        st["equity"], st["gross"] = round(book.equity(px), 2), round(book.gross(px) / max(book.equity(px), 1), 3)
        for s, p in book.pos.items():
            p["px"] = round(px[s], 2)
    state["time"] = now
    history = [h for h in history if h["d"] != today] + [{"d": today, "time": now, "eq": {k: st["equity"] for k, st in state["bots"].items()}}]
    save("state.json", state)
    save("trades.json", trades[-6000:])
    save("history.json", history)
    best = sorted(BOTS, key=lambda k: -state["bots"][k]["equity"])
    print(now, "Stilling:", ", ".join(f"{BOTS[k].name} {state['bots'][k]['equity']:.0f}" for k in best), f"| S&P 500 {state['bots']['SPY']['equity']:.0f}", flush=True)
    return True


def check(api):
    """Prøver det hele på seneste handelsdag uden at gemme noget: henter graferne og spørger alle bots."""
    began, sessions = time.time(), api.calendar(400, 40)
    today = datetime.now(NY).strftime("%Y-%m-%d")
    k = max(i for i, s in enumerate(sessions) if s["date"] < today)
    print("Kurser:", api.today(["SPY"]), "| næste handelsdag:", sessions[k + 1], flush=True)
    day = Day(api, sessions, k, set())
    print(f"Hentet på {time.time() - began:.0f} sekunder", flush=True)
    G = day.charts(day.closed())
    print(f"{G.ok(len(G.C) - 1).sum()} aktier er nemme at handle. Sidste graf {G.times[-1]}, {time.time() - began:.0f} sekunder", flush=True)
    for b in BOTS.values():
        mem, n, x = {}, 0, None
        for t in range(day.old, len(G.C)):
            y = b.decide(G, t, b.versions[0], mem)
            x, n = (x, n) if y is None else (y, n + 1)
        json.dumps(mem)
        print(f"{b.name}: skiftede {n} gange den dag, til sidst {x}", flush=True)


def main():
    began, api = time.time(), Alpaca("ALPACA_A_KEY", "ALPACA_A_SECRET")
    if "--check" in sys.argv:
        check(api)
        return
    sessions = api.calendar(400, 40)
    today = datetime.now(NY).strftime("%Y-%m-%d")
    k = next((i for i, s in enumerate(sessions) if s["date"] == today), None)
    if k is None:
        print("Børsen er lukket i dag.")
        return
    begin, end = (datetime.fromisoformat(f"{today}T{sessions[k][x]}").replace(tzinfo=NY) for x in ("open", "close"))
    if utc() > end or utc() < begin - timedelta(minutes=80):
        print("Børsen er lukket.")
        return
    state = load("state.json", {})
    held = {s for b in state.get("bots", {}).values() for s in b["pos"]} if state.get("season") == SEASON else set()
    day, done = Day(api, sessions, k, held), 0
    while utc() < end + timedelta(minutes=2) and time.time() - began < LIMIT:
        n = day.closed()
        # efter åbning handles der først på gårsdagens sidste graf, når dagens første forsinkede kurs er klar
        if n > done and utc() > begin + DELAY + timedelta(minutes=1):
            try:
                if step(api, day, n):
                    done = n
                    publish()
            except Exception:
                print("Runden fejlede, prøver igen:", traceback.format_exc()[-1500:], flush=True)
        time.sleep(45)


if __name__ == "__main__":
    main()
