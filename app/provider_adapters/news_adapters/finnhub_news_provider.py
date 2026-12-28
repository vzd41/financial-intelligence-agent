
import hashlib
from datetime import date, datetime, timezone

from app.schemas import InstrumentProfile, SourceItem


class FinnhubNewsProvider:
    """Instrumentumhoz kötött Finnhub híradapter."""

    def __init__(self, sdk):
        self.sdk = sdk

    @staticmethod
    def _parse_datetime(timestamp) -> datetime | None:
        if timestamp is None:
            return None

        try:
            return datetime.fromtimestamp(
                int(timestamp),
                tz=timezone.utc,
            )
        except (TypeError, ValueError, OSError):
            return None

    @staticmethod
    def _make_id(article: dict) -> str:
        article_id = article.get("id")

        if article_id is not None:
            return f"finnhub_{article_id}"

        identity = (
            article.get("url")
            or article.get("headline")
            or ""
        )

        digest = hashlib.sha256(
            identity.encode("utf-8")
        ).hexdigest()

        return f"finnhub_{digest[:24]}"

    def _to_source_item(
        self,
        article: dict,
        ticker: str,
    ) -> SourceItem | None:

        title = (
            article.get("headline") or ""
        ).strip()

        if not title:
            return None

        published_at = self._parse_datetime(
            article.get("datetime")
        )

        url = (
            article.get("url") or ""
        ).strip() or None

        publisher = (
            article.get("source") or "Finnhub"
        )

        return SourceItem(
            id=self._make_id(article),
            title=title,
            url=url,
            canonical_url=url,
            publisher=publisher,
            source_type="news",
            published_at=published_at,
            summary=article.get("summary") or None,
            text=None,
            metadata={
                "provider": "finnhub",
                "ticker": ticker,
                "finnhub_category": article.get("category"),
                "finnhub_related": article.get("related"),
            },
        )

    async def get_news(
        self,
        instrument: InstrumentProfile,
        *,
        start_date: date,
        end_date: date,
    ) -> list[SourceItem]:

        ticker = (
            instrument.identifiers.get("finnhub_symbol")
            or instrument.ticker
        )

        if not ticker:
            return []

        articles = await self.sdk.company_news(
            ticker,
            start=start_date,
            end=end_date,
        )

        items = []

        for article in articles:
            item = self._to_source_item(
                article,
                ticker,
            )

            if item is None:
                continue

            # Csak a kért időintervallumba eső hírek.
            if item.published_at is None:
                continue

            published_date = item.published_at.date()

            if not start_date <= published_date <= end_date:
                continue

            items.append(item)

        return items
