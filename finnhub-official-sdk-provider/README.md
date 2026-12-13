# Finnhub provider — official Python SDK

Install with `pip install -r requirements.txt`; set `FINNHUB_API_KEY` in the
environment. Do not commit the key.

```python
import asyncio
from finnhub_sdk_provider import FinnhubSDKProvider

async def main():
    async with FinnhubSDKProvider() as fh:
        print(await fh.search_instrument("Apple"))
        print(await fh.company_profile2("AAPL"))
        print(await fh.quote("AAPL"))
        print(await fh.basic_financials("AAPL"))
        print(await fh.company_news("AAPL"))
        print(await fh.news_sentiment("AAPL"))

asyncio.run(main())
```

The official `finnhub-python` SDK is synchronous, so the adapter runs calls
through `asyncio.to_thread`. Calls are serialized to protect the SDK session.
A process-local sliding-window limiter defaults to 50 requests/minute, with
cache, identical-request coalescing, and bounded retry/backoff.

The allowlist is conservative and configurable. Finnhub endpoint access is
plan-dependent: verify each endpoint in your own dashboard and current docs
before enabling it. This adapter does not assume candles, ETF holdings, bond
datasets, or advanced endpoints are part of Free. The limiter is per process;
use Redis when multiple workers share an API key. Finnhub Free is intended for
personal use; check terms before commercial/internal business use or
redistribution.

`company_profile()` supports ISIN lookup in the SDK. `symbol_lookup()` is a
name/symbol search, not a universal ISIN resolver. Map responses into the
agent's shared Pydantic models and preserve source, publication time, URL and
retrieval time. Missing values must remain unknown/null.
