"""Arenaens regler. Samme kode bruges til backtest og til de rigtige kørsler,
så begge bots altid er bundet af præcis de samme grænser.

Navne: "AAPL" er et køb, "-AAPL" er en short (væddemål på fald). Alle kurser i positions er grafens egne tal,
så en short er spejlvendt. Brug indicators.real() for at få den rigtige kurs."""
from indicators import real
from strategies import CORE, why_out

RULES = {
    "max_positions": 8,      # højst 8 aktier ad gangen
    "max_weight": 0.20,      # højst 20 % af formuen i hver, altså højst 160 % i alt med lånte penge
    "brake_drawdown": 0.25,  # nede over 25 % fra toppen: halve handler
    "short": True,
    "outside": 2,            # højst 2 af de 8 må komme uden for kernen på 50 aktier
    "risk": None,            # ingen fast grænse for risiko pr. handel
}


def decide(bot, ind, idx, found, positions, equity, peak, day, rules=RULES, ctx=None, closed=()):
    """Beslutninger lige nu.
    idx: {s: indeks for i dag}, found: [(s, signal)], closed: aktier lukket tidligere i dag
    Returnerer (luk {s: grund}, åbn [{symbol, qty, ...}], kandidater)."""
    ctx = ctx or {}
    brain, blocked = ctx.get("brain"), ctx.get("blocked", {})
    outs = {}
    for s, pos in positions.items():
        if s not in idx:
            continue
        if pos.get("seen") != day:      # dage tælles én gang, selv om der ses på aktien flere gange om dagen
            pos["days"], pos["seen"] = pos.get("days", 0) + 1, day
        bot.update(ind[s], idx[s], pos)
        why = why_out(bot, s, ind[s], idx[s], pos)
        if why:
            outs[s] = why

    held = {s.lstrip("-") for s in positions}
    cands = []
    for s, e in found:
        base, side = s.lstrip("-"), "short" if s[0] == "-" else "long"
        if base in held or (side == "short" and not rules["short"]):
            continue
        e = {"symbol": s, "price": float(ind[s]["c"][idx[s]]), **e}
        if base in closed:
            e["no"] = "blev lukket tidligere i dag"
        elif base in blocked:
            e["no"] = f"i karantæne {blocked[base][0]} handelsdage endnu efter tab"
        elif side == "short" and base in ctx.get("no_short", ()):
            e["no"] = "kan ikke shortes lige nu"
        elif brain and not brain.side[side].ok:
            e["no"] = ("short" if side == "short" else "køb") + " har tabt penge de sidste to år"
        elif brain:
            rank = bot.judge(e, brain)
            if rank is None:
                e["no"] = "for få signaler, der virker for tiden"
            else:
                e["rank"] = rank
        cands.append(e)
    cands.sort(key=lambda e: ("no" not in e, e["rank"]), reverse=True)

    worth = lambda s, p: p["qty"] * real(s, float(ind[s]["c"][idx[s]]) if s in idx else p["entry"])
    keep = {s: p for s, p in positions.items() if s not in outs}
    gross = sum(worth(s, p) for s, p in keep.items())
    longs = sum(worth(s, p) for s, p in keep.items() if s[0] != "-")
    limit = equity * rules.get("gross", rules["max_positions"] * rules["max_weight"])
    brake = 0.5 if equity < peak * (1 - rules["brake_drawdown"]) else 1
    out_n = sum(s.lstrip("-") not in CORE for s in keep)
    opens = []
    for e in cands:
        if "no" in e or len(keep) + len(opens) >= rules["max_positions"]:
            break
        s, short = e["symbol"], e["symbol"][0] == "-"
        outside = s.lstrip("-") not in CORE
        if outside and out_n >= rules["outside"]:
            e["no"] = "pladserne til aktier uden for kernen er brugt"
            continue
        price, stop = real(s, e["price"]), real(s, e["stop"])
        value = equity * rules["max_weight"] * brake * (1 if short else ctx.get("size", 1))
        if rules["risk"]:
            value = min(value, equity * rules["risk"] * brake * price / abs(price - stop))
        value = min(value, limit - gross) if short else min(value, limit - gross, equity * ctx.get("cap", 9) - longs)
        qty = int(value // price)
        if qty < 1 or value < 0.02 * equity:
            e["no"] = "der var ikke plads"
            continue
        gross += qty * price
        longs += 0 if short else qty * price
        out_n += outside
        opens.append({**e, "qty": qty, "stop": float(e["stop"])})
    return outs, opens, cands
