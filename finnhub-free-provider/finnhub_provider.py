"""Finnhub Free-tier async provider. Personal-use prototype only."""
from __future__ import annotations
import asyncio, os, time
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any
import httpx

BASE_URL = "https://finnhub.io/api/v1"

class FinnhubError(RuntimeError): pass
class FinnhubAccessError(FinnhubError): pass
class FinnhubRateLimitError(FinnhubError): pass

@dataclass
class FinnhubConfig:
    api_key: str
    requests_per_minute: int = 50  # safety margin below Free plan's 60/min
    timeout: float = 20.0
    retries: int = 3
    @classmethod
    def from_env(cls):
        key = os.getenv("FINNHUB_API_KEY", "").strip()
        if not key: raise ValueError("Set FINNHUB_API_KEY")
        return cls(key)

class _Limiter:
    def __init__(self, limit):
        self.limit, self.calls, self.lock = limit, deque(), asyncio.Lock()
    async def acquire(self):
        async with self.lock:
            while True:
                now = time.monotonic()
                while self.calls and now-self.calls[0] >= 60: self.calls.popleft()
                if len(self.calls) < self.limit:
                    self.calls.append(now); return
                await asyncio.sleep(max(0.05, 60-(now-self.calls[0])+0.05))

class FinnhubFreeProvider:
    # Deliberately excludes premium endpoints such as stock/candle.
    ALLOWED = {"search", "quote", "stock/profile2", "company-news",
               "news", "calendar/earnings", "stock/market-status"}

    def __init__(self, config=None):
        self.config = config or FinnhubConfig.from_env()
        self.client = None
        self.limiter = _Limiter(self.config.requests_per_minute)
        self.cache = {}
        self.cache_lock = asyncio.Lock()
        self.inflight = {}

    async def __aenter__(self):
        await self.start(); return self
    async def __aexit__(self, *args):
        await self.close()
    async def start(self):
        if self.client is None:
            self.client = httpx.AsyncClient(
                base_url=BASE_URL, timeout=self.config.timeout,
                headers={"X-Finnhub-Token": self.config.api_key})
    async def close(self):
        if self.client:
            await self.client.aclose(); self.client = None

    async def _get(self, endpoint, params=None, ttl=300):
        if endpoint not in self.ALLOWED:
            raise FinnhubAccessError(f"Endpoint not enabled in Free adapter: {endpoint}")
        await self.start()
        params = {k:v for k,v in (params or {}).items() if v is not None}
        key = (endpoint, tuple(sorted((k,str(v)) for k,v in params.items())))
        async with self.cache_lock:
            item = self.cache.get(key)
            if item and time.monotonic()-item[0] < ttl: return item[1]
            task = self.inflight.get(key)
            if task is None:
                task = asyncio.create_task(self._request(endpoint, params))
                self.inflight[key] = task
        try:
            result = await task
            async with self.cache_lock: self.cache[key] = (time.monotonic(), result)
            return result
        finally:
            async with self.cache_lock:
                if self.inflight.get(key) is task: self.inflight.pop(key, None)

    async def _request(self, endpoint, params):
        backoff = 1.0
        for attempt in range(self.config.retries+1):
            await self.limiter.acquire()
            try:
                r = await self.client.get("/"+endpoint, params=params)
            except httpx.HTTPError as e:
                if attempt == self.config.retries: raise FinnhubError(str(e)) from e
                await asyncio.sleep(backoff); backoff = min(backoff*2, 8); continue
            if r.status_code == 429:
                if attempt == self.config.retries:
                    raise FinnhubRateLimitError("Finnhub HTTP 429: rate limit exceeded")
                try: delay = float(r.headers.get("Retry-After", backoff))
                except ValueError: delay = backoff
                await asyncio.sleep(min(max(delay,1),60))
                backoff = min(backoff*2,16); continue
            if r.status_code in (401,403):
                raise FinnhubAccessError(f"Invalid key or plan-restricted endpoint (HTTP {r.status_code})")
            if r.status_code >= 500:
                if attempt == self.config.retries: raise FinnhubError(f"Finnhub HTTP {r.status_code}")
                await asyncio.sleep(backoff); backoff = min(backoff*2,8); continue
            if r.status_code >= 400: raise FinnhubError(f"Finnhub HTTP {r.status_code}: {r.text[:250]}")
            try: return r.json()
            except ValueError as e: raise FinnhubError("Invalid JSON response") from e
        raise FinnhubError("Request failed")

    async def search(self, query: str) -> list[dict[str,Any]]:
        if not query.strip(): return []
        data = await self._get("search", {"q":query.strip()}, ttl=3600)
        return data.get("result",[]) if isinstance(data,dict) else []

    async def company_profile(self, symbol=None, isin=None):
        if not symbol and not isin: raise ValueError("symbol or isin is required")
        data = await self._get("stock/profile2", {"symbol":symbol,"isin":isin}, ttl=21600)
        return data or None

    async def quote(self, symbol: str):
        d = await self._get("quote", {"symbol":symbol.upper()}, ttl=30)
        if not isinstance(d,dict) or d.get("c") in (None,0): return None
        return {"symbol":symbol.upper(),"price":d.get("c"),"change":d.get("d"),
                "change_percent":d.get("dp"),"high":d.get("h"),"low":d.get("l"),
                "open":d.get("o"),"previous_close":d.get("pc"),"timestamp":d.get("t"),
                "retrieved_at":datetime.now(timezone.utc).isoformat(),"source":"finnhub"}

    async def company_news(self, symbol, start=None, end=None):
        end = end or date.today(); start = start or end-timedelta(days=30)
        d = await self._get("company-news", {"symbol":symbol.upper(),
            "from":start.isoformat(),"to":end.isoformat()}, ttl=900)
        return d if isinstance(d,list) else []

    async def market_news(self, category="general"):
        if category not in {"general","forex","crypto","merger"}:
            raise ValueError("Unsupported news category")
        d = await self._get("news", {"category":category}, ttl=600)
        return d if isinstance(d,list) else []

    async def earnings_calendar(self, start=None, end=None, symbol=None):
        end = end or date.today(); start = start or end-timedelta(days=7)
        d = await self._get("calendar/earnings", {"from":start.isoformat(),
            "to":end.isoformat(),"symbol":symbol.upper() if symbol else None}, ttl=1800)
        return d.get("earningsCalendar",[]) if isinstance(d,dict) else []

    async def market_status(self, exchange="US"):
        return await self._get("stock/market-status", {"exchange":exchange}, ttl=900)

    async def healthcheck(self):
        q = await self.quote("AAPL")
        return {"provider":"finnhub","status":"ok" if q else "no_data",
                "checked_at":datetime.now(timezone.utc).isoformat()}
