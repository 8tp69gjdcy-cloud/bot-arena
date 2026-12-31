"""Lille Alpaca-klient, der kun henter kurser og børskalender. Den kan ikke handle."""
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Lock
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
        self.lock, self.next = Lock(), 0.0
        self.s.headers.update({"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})

    def _req(self, method, base, path, **kw):
        for attempt in range(9):
            with self.lock:             # højst 200 forespørgsler i minuttet er gratis
                wait = self.next - time.time()
                self.next = max(self.next, time.time()) + 0.31
            time.sleep(max(0, wait))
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

    def _bars(self, names, keys, col, M, frame, start, end):
        """Henter kurser for nogle aktier og lægger dem på plads i tabellerne."""
        cut, token = 10 if frame == "1Day" else 16, None
        while names:
            q = {"symbols": ",".join(names), "timeframe": frame, "start": start, "end": end, "adjustment": "all", "feed": "sip", "limit": 10000}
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
                for b in bars:
                    i = keys.get(b["t"][:cut])
                    if i is not None:
                        M[0][i, col[s]], M[1][i, col[s]], M[2][i, col[s]] = b["o"], b["c"], b["v"]
            token = data.get("next_page_token")
            if not token:
                return

    def _all(self, jobs, symbols, keys, frame):
        M = [np.full((len(keys), len(symbols)), np.nan, np.float32) for _ in range(3)]
        row, col = {k: i for i, k in enumerate(keys)}, {s: k for k, s in enumerate(symbols)}
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda x: self._bars(x[0], row, col, M, frame, x[1], x[2]), jobs))
        return M

    def daily(self, symbols, dates):
        """Dagskurser som tabeller (O, C, V): en række pr. dag og en kolonne pr. aktie."""
        return self._all([(symbols[k:k + 100], dates[0], dates[-1]) for k in range(0, len(symbols), 100)], symbols, dates, "1Day")

    def half_hours(self, symbols, keys, want=None):
        """Halvtimesgrafer som tabeller. Alpaca tæller i minutter (10.000 pr. svar), så der hentes én dag for få aktier ad gangen.
        want: {dag: aktier}, hvis det ikke er alle hver dag. Kurser under 16 minutter gamle er ikke gratis."""
        days, jobs = {}, []
        for k in keys:
            days.setdefault(k[:10], []).append(k)
        for d, ks in days.items():
            names, size = want[d] if want else symbols, max(1, 9990 // (30 * len(ks)))
            end = min(datetime.fromisoformat(ks[-1] + "+00:00") + timedelta(minutes=29), datetime.now(timezone.utc) - timedelta(minutes=16))
            jobs += [(names[k:k + size], ks[0] + ":00Z", end.strftime("%Y-%m-%dT%H:%M:%SZ")) for k in range(0, len(names), size)]
        return self._all(jobs, symbols, keys, "30Min")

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
