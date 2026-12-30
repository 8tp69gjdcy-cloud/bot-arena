"""Samler dashboardets data, så siden i Claude kan opdateres. Skriver kun lokalt.
Brug: python bots/bundle.py <mappe>   -> udskriver id'et for pakken"""
import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
load = lambda n: json.loads((DATA / f"{n}.json").read_text()) if (DATA / f"{n}.json").exists() else None
pack = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
core = {n: load(n) for n in ("history", "state", "trades", "reports", "meta", "arkiv")}
core["trades"], core["reports"] = (core["trades"] or [])[-400:], (core["reports"] or [])[-6:]
stamp = max(x for x in ((core["state"] or {}).get("time"), core["reports"][-1]["date"] if core["reports"] else "2000-01-01") if x)
for name, obj in (("core", core), ("grafer", {"backtest": load("backtest"), "versions": load("versions")})):
    doc = pack({"stamp": stamp, "json": pack(obj)})
    assert len(doc.encode()) < 250_000, f"{name} er for stor: {len(doc.encode())}"
    (out / f"{name}.json").write_text(doc)
print(stamp.replace(":", ""))
