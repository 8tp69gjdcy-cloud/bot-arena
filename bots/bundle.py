"""Samler dashboardets data i to filer, så siden i Claude kan opdateres. Skriver kun lokalt.
Brug: python bots/bundle.py <mappe>   -> udskriver id'et for pakken"""
import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "docs" / "data"
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
load = lambda n: json.loads((DATA / f"{n}.json").read_text()) if (DATA / f"{n}.json").exists() else None
pack = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
core = {n: load(n) for n in ("history", "state", "trades", "learning", "backtest", "reports")}
core["trades"] = (core["trades"] or [])[-300:]
core["reports"] = (core["reports"] or [])[-12:]
an = load("analysis")
stamp = max(x for x in ((core["learning"] or {}).get("time"), (core["reports"] or [{}])[-1].get("date"), an["time"]) if x)
ident = stamp.replace(":", "")
for name, obj in (("core", core), ("grafer", {"analysis": an})):
    doc = pack({"stamp": stamp, "json": pack(obj)})
    assert len(doc.encode()) < 250_000, f"{name} er for stor: {len(doc.encode())}"
    (out / f"{name}.json").write_text(doc)
print(ident)
