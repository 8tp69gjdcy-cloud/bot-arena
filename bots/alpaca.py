"""Lille Alpaca-klient der KUN kan tale med papirserveren (falske penge)."""
import os
import time
from datetime import datetime, timedelta, timezone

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
        for attempt in range(4):
            r = self.s.request(method, base + path, timeout=30, **kw)
            if r.status_code == 429:
                time.sleep(2 ** attempt)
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

    def positions(self):
        return {p["symbol"]: p for p in self._req("GET", PAPER_URL, "/v2/positions")}

    def cancel_all(self):
        self._req("DELETE", PAPER_URL, "/v2/orders")

    def order(self, symbol, qty, side):
        return self._req("POST", PAPER_URL, "/v2/orders", json={
            "symbol": symbol, "qty": str(qty), "side": side,
            "type": "market", "time_in_force": "day",
        })

    # --- kursdata ---
    def daily_closes(self, symbols, days):
        """{symbol: [(dato, lukkekurs), ...]} for de seneste `days` kalenderdage."""
        start = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
        out = {s: [] for s in symbols}
        token = None
        while True:
            params = {"symbols": ",".join(symbols), "timeframe": "1Day", "start": start,
                      "adjustment": "all", "feed": "iex", "limit": 10000}
            if token:
                params["page_token"] = token
            data = self._req("GET", DATA_URL, "/v2/stocks/bars", params=params)
            for sym, bars in (data.get("bars") or {}).items():
                out[sym].extend((b["t"][:10], float(b["c"])) for b in bars)
            token = data.get("next_page_token")
            if not token:
                return out
