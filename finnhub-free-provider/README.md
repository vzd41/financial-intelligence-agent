# Finnhub Free Provider

Install: `pip install -r requirements.txt`

Set `FINNHUB_API_KEY` in the environment. Never commit the key.

```python
import asyncio
from finnhub_provider import FinnhubFreeProvider

async def main():
    async with FinnhubFreeProvider() as fh:
        print(await fh.search("Apple"))
        print(await fh.company_profile(symbol="AAPL"))
        print(await fh.quote("AAPL"))
        print((await fh.company_news("AAPL"))[:5])

asyncio.run(main())
```

The adapter conservatively limits itself to 50 requests/minute (the Free plan
lists 60/minute), caches responses in process, coalesces identical concurrent
requests, and handles HTTP 429 with Retry-After/backoff. The limiter is
process-local: use Redis if multiple workers share the same API key.

Premium endpoints are intentionally not exposed; notably, do not depend on
`/stock/candle` for historical OHLCV on the Free plan. Finnhub Free is for
personal use. Verify current provider terms before business/internal company
use, public display, or redistribution.

Map provider responses into your existing Pydantic models in the graph layer.
Keep publication timestamps, URLs, source and retrieval timestamps. Missing
data must remain null/unknown, not zero. Yahoo Finance should remain the
broader market-data fallback.
