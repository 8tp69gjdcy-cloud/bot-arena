"""Lille Alpaca-klient, der kun henter kurser og børskalender. Den kan ikke handle."""
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import requests

PAPER_URL = "https://paper-api.alpaca.markets"  # hardkodet: ingen rigtige penge
DATA_URL = "https://data.alpaca.markets"


class Alpaca:
    def __init__(self, key_env: str, secret_env: str):
        # strip(): fjerner mellemrum/linjeskift der kan komme med ved indsættelse
        key = (os.environ.get(key_env) or "").strip()
        secret = (os.environ.get(secret_env) or "").strip()
        if not key or not secret:
            raise SystemExit(f"Mangler hemmeligheden {key_env} eller {secret_env}")
        self.s = requests.Session()
        self.s.headers.update({"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})

    def _req(self, method, base, path, **kw):
        for attempt in range(9):
            try:
                r = self.s.request(method, base + path, timeout=60, **kw)
            except requests.RequestException as e:
                print("Prøver igen:", type(e).__name__)
                time.sleep(min(2 ** attempt, 20))
                continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(min(2 ** attempt, 20))
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:300]}")
            return r.json() if r.text else None
        raise RuntimeError(f"{method} {path}: for mange forsøg")

    # --- konto ---
    def account(self):
        acc = self._req("GET", PAPER_URL, "/v2/account")
        # Sikkerhedsnet: papirkonti har numre der starter med "PA".
        if not str(acc.get("account_number", "")).startswith("PA"):
            raise SystemExit("Kontoen ligner ikke en papirkonto. Stopper.")
        return acc

    def clock(self):
        return self._req("GET", PAPER_URL, "/v2/clock")

    def calendar(self, back, ahead):
        """Handelsdage fra `back` dage siden til `ahead` dage frem: [{date, open, close}] i New York-tid."""
        ny = datetime.now(ZoneInfo("America/New_York"))
        q = self._req("GET", PAPER_URL, "/v2/calendar", params={"start": (ny - timedelta(days=back)).strftime("%Y-%m-%d"), "end": (ny + timedelta(days=ahead)).strftime("%Y-%m-%d")})
        return [{k: x[k] for k in ("date", "open", "close")} for x in q]

    # --- kursdata ---
    def assets(self, status="active"):
        return self._req("GET", PAPER_URL, "/v2/assets", params={"status": status, "asset_class": "us_equity"})

    def grid(self, symbols, keys, frame):
        """Færdige kurser som tabeller (O, C, V) med en række pr. nøgle og en kolonne pr. aktie. Kurser under 16 minutter gamle er ikke gratis."""
        n = 10 if frame == "1Day" else 16
        row, size = {k: i for i, k in enumerate(keys)}, 100 if frame == "1Day" else 40
        M = [np.full((len(keys), len(symbols)), np.nan, np.float32) for _ in range(3)]
        col = {s: k for k, s in enumerate(symbols)}
        end = datetime.now(timezone.utc) - timedelta(minutes=16)
        if frame == "1Day":
            stop = keys[-1]
        else:
            stop = min(datetime.fromisoformat(keys[-1] + "+00:00") + timedelta(minutes=29), end).strftime("%Y-%m-%dT%H:%M:%SZ")
        start = keys[0] if frame == "1Day" else keys[0] + ":00Z"

        def part(names):
            token = None
            while names:
                q = {"symbols": ",".join(names), "timeframe": frame, "start": start, "end": stop, "adjustment": "all", "feed": "sip", "limit": 10000}
                if token:
                    q["page_token"] = token
                try:
                    data = self._req("GET", DATA_URL, "/v2/stocks/bars", params=q)
                except RuntimeError as e:
                    bad = re.search(r"invalid symbol: ([A-Za-z0-9./_-]+)", str(e))
                    if not bad or bad.group(1) not in names:
                        raise
                    names, token = [s for s in names if s != bad.group(1)], None
                    continue
                for s, bars in (data.get("bars") or {}).items():
                    k = col[s]
                    for b in bars:
                        i = row.get(b["t"][:n])
                        if i is not None:
                            M[0][i, k], M[1][i, k], M[2][i, k] = b["o"], b["c"], b["v"]
                token = data.get("next_page_token")
                if not token:
                    return
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(part, [list(symbols[k:k + size]) for k in range(0, len(symbols), size)]))
        return M

    def today(self, symbols):
        """Dagens kurser indtil nu: {symbol: {o, h, l, c, v, d}}. Helst alle børser, 15 min. forsinket."""
        for feed in ("delayed_sip", "iex"):
            try:
                out = {}
                for k in range(0, len(symbols), 150):
                    data = self._req("GET", DATA_URL, "/v2/stocks/snapshots", params={"symbols": ",".join(symbols[k:k + 150]), "feed": feed})
                    for s, x in (data.get("snapshots") or data).items():
                        b = (x or {}).get("dailyBar")
                        if b:
                            # iex er kun én børs, så dens volumen kan ikke sammenlignes med normalen
                            out[s] = {"d": b["t"][:10], **{q: float(b[q]) for q in "ohlc"}, "v": float(b["v"]) if feed != "iex" else 0.0}
                return out
            except RuntimeError as e:
                if feed == "iex":
                    raise
                print("Skifter til iex:", str(e)[:120])
