"""Async adapter for Finnhub official finnhub-python SDK."""
from __future__ import annotations
import asyncio, os, random, time
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any
import finnhub

class FinnhubError(RuntimeError): pass

class FinnhubAccessError(FinnhubError): pass

class FinnhubAuthenticationError(Exception):
    """Invalid or missing Finnhub API key."""

class FinnhubPlanAccessError(Exception):
    """Endpoint unavailable under the current Finnhub subscription."""

class FinnhubRateLimitError(FinnhubError): pass


@dataclass
class FinnhubConfig:
    api_key: str
    requests_per_minute: int = 50
    max_retries: int = 3
    cache_ttl_seconds: int = 300
    enabled_methods: frozenset[str] = field(default_factory=lambda: frozenset({
        "symbol_lookup",
        "company_profile",
        "company_profile2",
        "quote",
        "company_basic_financials",
        "company_news",
        "general_news",
        "earnings_calendar",
        "recommendation_trends",
        # "news_sentiment"  # Free csomagban nem feltételezzük az elérhetőségét
    }))
    @classmethod
    def from_env(cls):
        key = os.getenv("FINNHUB_API_KEY", "").strip()
        if not key: raise ValueError("FINNHUB_API_KEY is required")
        return cls(api_key=key)

class SlidingWindowLimiter:
    def __init__(self, limit):
        self.limit, self.calls, self.lock = limit, deque(), asyncio.Lock()
    async def acquire(self):
        async with self.lock:
            while True:
                now = time.monotonic()
                while self.calls and now-self.calls[0] >= 60: self.calls.popleft()
                if len(self.calls) < self.limit:
                    self.calls.append(now); return
                await asyncio.sleep(max(.05, 60-(now-self.calls[0])+.05))

class FinnhubSDKProvider:
    """Finnhub official SDK adapter. SDK calls run in worker threads."""
    def __init__(self, config=None, client=None):
        self.config = config or FinnhubConfig.from_env()
        self._client = client or finnhub.Client(api_key=self.config.api_key)
        self._limiter = SlidingWindowLimiter(self.config.requests_per_minute)
        self._cache, self._inflight = {}, {}
        self._cache_lock, self._sdk_lock = asyncio.Lock(), asyncio.Lock()

    async def __aenter__(self): return self
    async def __aexit__(self, *args): await self.close()

    async def close(self):
        close_method = getattr(self._client, "close", None)

        if callable(close_method):
            await asyncio.to_thread(close_method)

    def _allowed(self, name):
        if name not in self.config.enabled_methods:
            raise FinnhubAccessError(f"{name} disabled; verify Free-plan entitlement before enabling")

    @staticmethod
    def _status(exc: Exception) -> int | None:
        for candidate in (
            getattr(exc, "status_code", None),
            getattr(exc, "status", None),
            getattr(getattr(exc, "response", None), "status_code", None),
            getattr(getattr(exc, "resp", None), "status", None),
        ):
            try:
                if candidate is not None:
                    return int(candidate)
            except (TypeError, ValueError):
                pass

        return None

    async def _call(self, name, *args, ttl=None, **kwargs):
        self._allowed(name)
        ttl = self.config.cache_ttl_seconds if ttl is None else ttl
        key = (name, repr(args), repr(sorted(kwargs.items())))
        async with self._cache_lock:
            item = self._cache.get(key)
            if item and time.monotonic()-item[0] < ttl: return item[1]
            task = self._inflight.get(key)
            if task is None:
                task = asyncio.create_task(self._retry_call(name,args,kwargs))
                self._inflight[key] = task
        try:
            result = await task
            async with self._cache_lock: self._cache[key] = (time.monotonic(),result)
            return result
        finally:
            async with self._cache_lock:
                if self._inflight.get(key) is task: self._inflight.pop(key,None)

    async def _retry_call(self, name, args, kwargs):
        method = getattr(self._client,name)
        delay = 1.0
        for attempt in range(self.config.max_retries+1):
            await self._limiter.acquire()
            try:
                # Serialize access to the SDK's underlying synchronous session.
                async with self._sdk_lock:
                    return await asyncio.to_thread(method,*args,**kwargs)
            except Exception as exc:
                status, msg = self._status(exc), str(exc).lower()
                
                if status == 401:
                    raise FinnhubAuthenticationError(
                        "Invalid Finnhub API key."
                    ) from exc

                if status == 403:
                    raise FinnhubPlanAccessError(
                        f"Finnhub endpoint '{method}' is not "
                        "available under the current subscription."
                    ) from exc
                
                limited = status == 429 or "429" in msg or "rate limit" in msg
                if attempt >= self.config.max_retries:
                    if limited: raise FinnhubRateLimitError("Finnhub rate limit exceeded") from exc
                    raise FinnhubError(f"Finnhub SDK {name} failed: {exc}") from exc
                await asyncio.sleep(min(delay,30)+random.uniform(0,.25))
                delay = min(delay*2,30)

    async def search_instrument(self, query):
        if not query.strip(): return []
        r = await self._call("symbol_lookup",query.strip(),ttl=3600)
        return r.get("result",[]) if isinstance(r,dict) else []

    async def company_profile(self,symbol=None,isin=None):
        if not symbol and not isin: raise ValueError("symbol or ISIN required")
        return await self._call("company_profile",symbol=symbol,isin=isin,ttl=21600)

    async def company_profile2(self,symbol):
        return await self._call("company_profile2",symbol=symbol,ttl=21600)

    async def quote(self,symbol):
        r = await self._call("quote",symbol.upper(),ttl=30)
        if not isinstance(r,dict) or r.get("c") in (None,0): return None
        return {"symbol":symbol.upper(),"price":r.get("c"),"change":r.get("d"),
          "change_percent":r.get("dp"),"high":r.get("h"),"low":r.get("l"),
          "open":r.get("o"),"previous_close":r.get("pc"),"timestamp":r.get("t"),
          "retrieved_at":datetime.now(timezone.utc).isoformat(),"source":"finnhub"}

    async def basic_financials(self,symbol,metric="all"):
        return await self._call("company_basic_financials",symbol.upper(),metric,ttl=21600)

    async def company_news(self,symbol,start=None,end=None):
        end=end or date.today(); start=start or end-timedelta(days=30)
        r=await self._call("company_news",symbol.upper(),_from=start.isoformat(),
                           to=end.isoformat(),ttl=900)
        return r if isinstance(r,list) else []

    async def general_news(self,category="general"):
        if category not in {"general","forex","crypto","merger"}: raise ValueError("invalid category")
        r=await self._call("general_news",category,ttl=600)
        return r if isinstance(r,list) else []

    async def earnings_calendar(self,start=None,end=None,symbol=None):
        end=end or date.today(); start=start or end-timedelta(days=7)
        r=await self._call("earnings_calendar",_from=start.isoformat(),to=end.isoformat(),
                           symbol=symbol.upper() if symbol else "",international=False,ttl=1800)
        return r.get("earningsCalendar",[]) if isinstance(r,dict) else []

    async def recommendations(self,symbol):
        r=await self._call("recommendation_trends",symbol.upper(),ttl=21600)
        return r if isinstance(r,list) else []

    async def news_sentiment(self,symbol):
        return await self._call("news_sentiment",symbol.upper(),ttl=1800)

    async def healthcheck(self):
        q=await self.quote("AAPL")
        return {"provider":"finnhub","sdk":"finnhub-python",
                "status":"ok" if q else "no_data",
                "checked_at":datetime.now(timezone.utc).isoformat()}
