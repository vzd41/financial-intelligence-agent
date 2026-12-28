
import asyncio
import hashlib
from datetime import date, datetime, timezone

import yfinance as yf

from app.schemas import InstrumentProfile, SourceItem


class YahooNewsProvider:
    """Instrumentumhoz kötött Yahoo Finance híradapter."""

    def __init__(self, max_results: int = 100):
        self.max_results = max_results

    @staticmethod
    def _parse_datetime(value) -> datetime | None:
        if not value:
            return None

        try:
            if isinstance(value, (int, float)):
                return datetime.fromtimestamp(
                    value,
                    tz=timezone.utc,
                )

            parsed = datetime.fromisoformat(
                str(value).replace("Z", "+00:00")
            )

            if parsed.tzinfo is None:
                parsed = parsed.replace(
                    tzinfo=timezone.utc
                )

            return parsed.astimezone(timezone.utc)

        except (TypeError, ValueError, OSError):
            return None

    @staticmethod
    def _nested_url(value) -> str | None:
        if isinstance(value, dict):
            return value.get("url")

        return None

    @staticmethod
    def _make_id(article: dict, url: str | None, title: str) -> str:
        content = article.get("content") or {}

        article_id = (
            content.get("id")
            or article.get("id")
        )

        if article_id:
            return f"yahoo_{article_id}"

        identity = url or title

        digest = hashlib.sha256(
            identity.encode("utf-8")
        ).hexdigest()

        return f"yahoo_{digest[:24]}"

    def _to_source_item(
        self,
        article: dict,
        ticker: str,
    ) -> SourceItem | None:

        content = article.get("content") or {}

        title = (
            content.get("title") or ""
        ).strip()

        if not title:
            return None

        url = (
            self._nested_url(
                content.get("canonicalUrl")
            )
            or self._nested_url(
                content.get("clickThroughUrl")
            )
        )

        provider = content.get("provider") or {}

        if isinstance(provider, dict):
            publisher = (
                provider.get("displayName")
                or "Yahoo Finance"
            )
        else:
            publisher = "Yahoo Finance"

        published_at = self._parse_datetime(
            content.get("pubDate")
        )

        summary = (
            content.get("summary")
            or content.get("description")
            or None
        )

        return SourceItem(
            id=self._make_id(
                article,
                url,
                title,
            ),
            title=title,
            url=url,
            canonical_url=url,
            publisher=publisher,
            source_type="news",
            published_at=published_at,
            summary=summary,
            text=None,
            metadata={
                "provider": "yahoo",
                "ticker": ticker,
                "yahoo_content_type": content.get("contentType"),
            },
        )

    def _fetch_news_sync(self, ticker: str) -> list[dict]:
        stock = yf.Ticker(ticker)

        return stock.get_news(
            count=self.max_results,
            tab="news",
        )

    async def get_news(
        self,
        instrument: InstrumentProfile,
        *,
        start_date: date,
        end_date: date,
    ) -> list[SourceItem]:

        ticker = (
            instrument.identifiers.get("yahoo_symbol")
            or instrument.ticker
        )

        if not ticker:
            return []

        articles = await asyncio.to_thread(
            self._fetch_news_sync,
            ticker,
        )

        items = []

        for article in articles:
            item = self._to_source_item(
                article,
                ticker,
            )

            if item is None:
                continue

            # Ismeretlen dátumú hírt nem fogadunk el,
            # mert nem tudjuk ellenőrizni a tier időablakát.
            if item.published_at is None:
                continue

            published_date = item.published_at.date()

            if not start_date <= published_date <= end_date:
                continue

            items.append(item)

        return items
