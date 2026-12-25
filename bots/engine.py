"""Arenaens regler. Samme kode bruges til backtest og til de rigtige kørsler,
så begge bots altid er bundet af præcis de samme grænser."""

RULES = {
    "max_positions": 8,      # højst 8 aktier ad gangen
    "max_weight": 0.20,      # højst 20 % af formuen i én aktie
    "risk": 0.01,            # højst 1 % af formuen tabes, hvis stoppet rammes
    "cash_buffer": 0.03,     # mindst 3 % kontanter, aldrig lånte penge
    "brake_drawdown": 0.10,  # nede over 10 % fra toppen: halv risiko
}


def decide(bot, ind, idx, positions, equity, peak, rules=RULES):
    """Dagens beslutninger ud fra lukkekurserne.
    ind: {symbol: indikatorer}, idx: {symbol: dagens indeks}, positions: {symbol: pos}
    Returnerer (sælg {symbol: grund}, køb [{symbol, qty, ...}], kandidater)."""
    sells = {}
    for s, pos in positions.items():
        if s not in idx:
            continue
        pos["days"] = pos.get("days", 0) + 1
        bot.update(ind[s], idx[s], pos)
        why = bot.exit(ind[s], idx[s], pos)
        if why:
            sells[s] = why

    cands = []
    for s, i in idx.items():
        if s in positions:
            continue
        e = bot.entry(ind[s], i)
        if e:
            cands.append({"symbol": s, "price": float(ind[s]["c"][i]), **e})
    cands.sort(key=lambda e: e["rank"] if getattr(bot, "rs", False) else (e["score"], e["rank"]), reverse=True)

    keep = {s: p for s, p in positions.items() if s not in sells}
    invested = sum(p["qty"] * (float(ind[s]["c"][idx[s]]) if s in idx else p["entry"]) for s, p in keep.items())
    room = equity * (1 - rules["cash_buffer"]) - invested
    risk = rules["risk"] * (0.5 if equity < peak * (1 - rules["brake_drawdown"]) else 1)
    buys = []
    for e in cands:
        if len(keep) + len(buys) >= rules["max_positions"]:
            break
        dist = e["price"] - e["stop"]
        if dist <= 0:
            continue
        value = min(equity * risk / dist * e["price"], equity * rules["max_weight"], room)
        qty = int(value // e["price"])
        if qty < 1 or value < 0.02 * equity:
            continue
        room -= qty * e["price"]
        buys.append({**e, "qty": qty, "stop": float(e["stop"])})
    return sells, buys, cands
