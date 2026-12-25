"""Kører begge bots på Alpacas PAPIRKONTI (falske penge). Kaldes hver time, mens børsen er åben.

I state.json hedder et køb "AAPL" og en short "-AAPL", og kurserne er grafens egne (spejlet for short).

python bots/run.py            # handl (kun når markedet er åbent) og log
python bots/run.py --plan     # vis hvad de ville gøre, ingen handler. Skriver kun analysis.json, learning.json og universe.json
python bots/run.py --check    # tjek kun forbindelsen
"""
import copy
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import indicators as ta
import learn
import macro
import scan
from alpaca import Alpaca
from engine import decide
from indicators import real
from strategies import BOTS, CORE, UNIVERSE, WARMUP, find

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
CHART_DAYS = 90
CALM = 45   # minutter efter åbning, før der må åbnes nye handler. De første kurser hopper for meget


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def save(name, obj):
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=float))


def universe(api, day):
    """Kernen plus de 300 mest handlede aktier. Listen fornyes en gang om måneden."""
    u = load("universe.json", None)
    if not u or (datetime.fromisoformat(day) - datetime.fromisoformat(u["date"])).days > 30:
        u = {"date": day, "symbols": scan.top(api, scan.stocks(api), day)}
        save("universe.json", u)
        print("Ny markedsliste:", len(u["symbols"]), "aktier")
    return sorted(CORE | set(u["symbols"]))


def market(api, is_open):
    ny = datetime.now(ZoneInfo("America/New_York"))
    today = ny.strftime("%Y-%m-%d")
    names = universe(api, (ny - timedelta(days=1)).strftime("%Y-%m-%d"))
    bars = api.daily_bars(names + macro.ETFS, (ny - timedelta(days=1500)).strftime("%Y-%m-%d"))
    etf = {s: ta.compute(bars.pop(s)) for s in macro.ETFS if len(bars.get(s, {"d": []})["d"]) > WARMUP}
    spy, day = etf["SPY"], etf["SPY"]["d"][-1]
    if is_open:     # læg dagens kurser indtil nu på som en ufærdig dag
        for s, t in api.today([s for s in names if bars[s]["d"]]).items():
            if s in bars and t["d"] == today and bars[s]["d"][-1] < today:
                for k in "dohlcv":
                    bars[s][k].append(t[k])
        day = today
    ind = {}
    for s in names:
        if len(bars[s]["d"]) > WARMUP and min(bars[s]["l"]) > 0:
            ta.pair(ind, s, bars[s])
    macro.tag_sectors(ind, etf)
    mac = macro.compute(etf, {s: ind[s] for s in UNIVERSE if s in ind}, {k: macro.fred(k) for k in macro.FRED})
    # Kun aktier med en kurs for i dag er med i beslutningen.
    idx = {s: len(x["d"]) - 1 for s, x in ind.items() if x["d"][-1] == day}
    ok = {a["symbol"]: a for a in api.assets()}
    no_short = {s for s in names if not (ok.get(s, {}).get("shortable") and ok[s].get("easy_to_borrow"))}
    idx = {s: i for s, i in idx.items() if ok.get(s.lstrip("-"), {}).get("tradable")}
    minutes = (ny.hour - 9) * 60 + ny.minute - 30
    return ind, spy, day, idx, mac, no_short, minutes


def lessons(bot, ind, spy, mac, own):
    """Alt, hvad botten har lært indtil nu. Samme regnestykke som i backtesten."""
    last = spy["d"][-1]
    shadow, _ = learn.shadows(bot, ind, mac, WARMUP)
    level = mac[last]["level"]
    brain = learn.Brain(shadow, own, ind["AAPL"]["d"][-1], spy["d"][max(0, len(spy["d"]) - 1 - learn.WINDOW)], level)
    blocked = learn.quarantine(own, spy["d"])
    long, short = brain.side["long"], brain.side["short"]
    ctx = {"brain": brain, "blocked": blocked, **macro.LEVELS[level if long.brake else "medvind"]}
    sigs = lambda x: sorted(({"signal": k, **{q: round(v[q], 3) for q in ("n", "win", "r", "t", "weight")}} for k, v in x.sig.items()), key=lambda v: -v["r"])
    known = {"day": last, "level": level, "brake": long.brake, "cap": ctx["cap"], "level_n": long.level_n, "level_r": round(long.level_r, 3),
             "quarantine": {s: {"left": a, "losses": n} for s, (a, n) in blocked.items()},
             **{k: {"n": x.n, "base_r": round(x.base, 3), "ok": x.ok, "signals": sigs(x)} for k, x in (("long", long), ("short", short))}}
    return ctx, known


def sync(st, held):
    """Papirkontoen er facit: ret antal og kurs, og glem det, der ikke er på kontoen."""
    for s in list(st["positions"]):
        p = held.get(s.lstrip("-"))
        if not p or (float(p["qty"]) < 0) != (s[0] == "-"):
            st["positions"].pop(s)
            continue
        pos = st["positions"][s]
        pos["qty"], pos["entry"] = abs(int(float(p["qty"]))), real(s, float(p["avg_entry_price"]))


def chart(ind, s, bot):
    x = ind[s.lstrip("-")]
    r = lambda v: [None if v_ != v_ else round(float(v_), 2) for v_ in v[-CHART_DAYS:]]
    return {"d": x["d"][-CHART_DAYS:], **{k: r(x[k]) for k in ("o", "h", "l", "c", "sma200") + (("sma50",) if bot == "A" else ("bb_up", "bb_low"))}}


def view(bot, ind, idx, st, opens, outs, cands, equity):
    """Det, dashboardet viser: hvad botten har og kigger på, og hvorfor. Alt i rigtige kurser."""
    name = lambda s: {"symbol": s.lstrip("-"), "side": "short" if s[0] == "-" else "long"}
    out = {"positions": [], "buys": [], "sells": [{**name(s), "why": w} for s, w in outs.items()]}
    gross = 0
    for s, p in st["positions"].items():
        if s in idx:
            close = real(s, float(ind[s]["c"][idx[s]]))
            gross += p["qty"] * close
            out["positions"].append({**name(s), "qty": p["qty"], "entry": round(real(s, p["entry"]), 2), "stop": round(real(s, p["stop"]), 2), "date": p["date"],
                                     "days": p["days"], "signals": p["signals"], "close": round(close, 2), "chart": chart(ind, s, bot)})
    out["gross"] = round(gross / equity, 3)
    new = {b["symbol"] for b in opens}
    for b in opens:
        s = b["symbol"]
        out["buys"].append({**name(s), "qty": b["qty"], "price": round(real(s, b["price"]), 2), "stop": round(real(s, b["stop"]), 2), "signals": b["signals"], "chart": chart(ind, s, bot)})
    out["watch"] = [{**name(c["symbol"]), "signals": c["signals"], "no": c.get("no", "der var ikke plads")} for c in cands if c["symbol"] not in new][:6]
    return out


def main():
    plan, check = "--plan" in sys.argv, "--check" in sys.argv
    apis = {k: Alpaca(f"ALPACA_{k}_KEY", f"ALPACA_{k}_SECRET") for k in BOTS}
    for k, api in apis.items():
        print(f"{BOTS[k].name}: forbundet til papirkonto, formue {float(api.account()['equity']):,.2f} USD")
    if check:
        print("Kurser fra i dag eller seneste dag:", apis["A"].today(["AAPL", "SPY"]))
        print("Aktier, der kan shortes:", sum(bool(a.get("easy_to_borrow")) for a in apis["A"].assets()))
        return
    is_open = apis["A"].clock()["is_open"]
    if not is_open and not plan:
        print("Markedet er lukket. Ingen handler.")
        return

    ind, spy, day, idx, mac, no_short, minutes = market(apis["A"], is_open)
    last = spy["d"][-1]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    today = now[:10]
    spy_now = apis["A"].today(["SPY"]).get("SPY", {}).get("c") if is_open else None
    spy_now = round(float(spy_now or spy["c"][-1]), 2)
    state = load("state.json", {"season": 2, "start": None, "bots": {}})
    history, trades = load("history.json", []), load("trades.json", [])
    analysis = {"time": now, "day": day, "planned": plan, "macro": mac[last], "universe": len(ind) // 2, "bots": {}}
    learning = {"time": now, "macro": mac[last], "bots": {}}
    entry = {"time": now, "season": state["season"], "spy": spy_now, "bots": {}}

    for k, bot in BOTS.items():
        api = apis[k]
        equity = float(api.account()["equity"])
        st = state["bots"].setdefault(k, {"start_equity": None, "peak": equity, "positions": {}})
        if plan:
            st = copy.deepcopy(st)
        held = api.positions()
        sync(st, held)
        st["peak"] = max(st["peak"], equity)
        mine = {s.lstrip("-") for s in st["positions"]}
        old = {s: float(p["qty"]) for s, p in held.items() if s not in mine}  # rester fra den gamle strategi
        own = [t for t in trades if t["bot"] == k]
        ctx, learning["bots"][k] = lessons(bot, ind, spy, mac, own)
        ctx["no_short"] = no_short
        closed = {t["symbol"] for t in own if t["out"] == today} | set(old)     # aldrig ind og ud af samme aktie samme dag
        found = [(s, e) for s, i in idx.items() if (e := find(bot, s, ind[s], i))]
        outs, opens, cands = decide(bot, ind, idx, found, st["positions"], equity, st["peak"], day, ctx=ctx, closed=closed)
        if not plan and minutes < CALM:
            opens = []
        analysis["bots"][k] = view(k, ind, idx, st, opens, outs, cands, equity)
        print(f"{bot.name}: lukker {list(outs) + list(old)}, åbner {[(b['symbol'], b['qty'], b['signals']) for b in opens]}, {len(found)} signaler")
        if plan:
            continue

        if st["start_equity"] is None:
            st["start_equity"], st["peak"] = round(equity, 2), equity
            state["start"] = state["start"] or {"date": today, "spy": spy_now}
        log = []

        def send(symbol, qty, side):
            try:
                api.order(symbol, qty, side)
                return True
            except RuntimeError as e:
                print("  Ordre afvist:", e)
                return False

        api.cancel_all()
        for s, q in old.items():
            if send(s, abs(int(q)) if q == int(q) else abs(q), "sell" if q > 0 else "buy"):
                log.append({"side": "SÆLG", "symbol": s, "qty": abs(q), "why": "ryddes ud: købt af den gamle strategi"})
        for s, why in outs.items():
            p, short, base = st["positions"][s], s[0] == "-", s.lstrip("-")
            if send(base, p["qty"], "buy" if short else "sell"):
                px, en = float(held[base]["current_price"]), real(s, p["entry"])
                sign = -1 if short else 1
                rr = lambda v: round(learn.result_r(s, p["entry"], p["stop0"], v, p["atr"]), 3)
                log.append({"side": "DÆK" if short else "SÆLG", "symbol": base, "qty": p["qty"], "why": why})
                trades.append({"bot": k, "symbol": base, "side": "short" if short else "long", "in": p["date"], "out": today, "days": p["days"], "entry": round(en, 2),
                               "exit": round(px, 2), "ret": round(sign * (px / en - 1), 4), "r": rr(real(s, px)), "best_r": rr(max(p.get("high", 0), real(s, px))),
                               "level": p["level"], "pnl": round(sign * p["qty"] * (px - en), 2), "why": why, "signals": p["signals"]})
                st["positions"].pop(s)
        for b in opens:
            s, short = b["symbol"], b["symbol"][0] == "-"
            if send(s.lstrip("-"), b["qty"], "sell" if short else "buy"):
                log.append({"side": "SHORT" if short else "KØB", "symbol": s.lstrip("-"), "qty": b["qty"], "why": ", ".join(b["signals"])})
                st["positions"][s] = {"qty": b["qty"], "entry": b["price"], "stop": b["stop"], "stop0": b["stop"], "atr": float(ind[s]["atr"][idx[s]]),
                                      "date": today, "days": 0, "seen": day, "signals": b["signals"], "level": mac[last]["level"]}
        entry["bots"][k] = {"equity": round(equity, 2), "positions": sorted(st["positions"]), "trades": log}
        # Gem efter hver bot, så intet går tabt, hvis den næste fejler.
        save("state.json", state)
        save("trades.json", trades)

    if learning["bots"]:
        save("analysis.json", analysis)
        save("learning.json", learning)
    if entry["bots"] and not plan:
        # Én linje pr. dag: seneste formue og alle dagens handler.
        if history and history[-1]["time"][:10] == today and history[-1].get("season") == state["season"]:
            before = history.pop()["bots"]
            for k, b in entry["bots"].items():
                b["trades"] = before.get(k, {"trades": []})["trades"] + b["trades"]
            entry["bots"] = {**before, **entry["bots"]}
        history.append(entry)
        save("history.json", history)


if __name__ == "__main__":
    main()
