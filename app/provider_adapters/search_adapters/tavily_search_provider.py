
import asyncio
import hashlib
from datetime import datetime, timezone
from urllib.parse import urlsplit

from tavily import AsyncTavilyClient

from app.config import settings
from app.schemas import SourceItem


class TavilySearchProvider:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        max_results: int = 5,
        search_depth: str = "advanced",
        topic: str = "news",
    ):
        self.api_key = api_key or settings.tavily_api_key

        self.client = AsyncTavilyClient(
            api_key=self.api_key or None
        )

        self.max_results = max_results
        self.search_depth = search_depth
        self.topic = topic

        self._semaphore = asyncio.Semaphore(
            settings.search_max_concurrency
        )

    @staticmethod
    def _parse_datetime(value: str | None) -> datetime | None:
        if not value:
            return None

        try:
            parsed = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )

            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)

            return parsed
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _make_id(url: str | None, title: str) -> str:
        identity = (url or title).strip().lower()

        digest = hashlib.sha256(
            identity.encode("utf-8")
        ).hexdigest()

        return f"tavily_{digest[:24]}"

    @staticmethod
    def _publisher_from_url(url: str | None) -> str | None:
        if not url:
            return None

        hostname = urlsplit(url).hostname

        if not hostname:
            return None

        return hostname.removeprefix("www.")

    def _to_source_item(
        self,
        result: dict,
        query: str,
    ) -> SourceItem | None:
        title = (result.get("title") or "").strip()
        url = (result.get("url") or "").strip() or None

        if not title or not url:
            return None

        summary = result.get("content") or None
        full_text = result.get("raw_content") or None

        # Encoding diagnostic: ASCII-safe representation.
        print("TAVILY SUMMARY ASCII:", ascii((summary or "")[:500]))
        print("TAVILY RAW CONTENT ASCII:", ascii((full_text or "")[:1000]))

        score = result.get("score")

        try:
            relevance = max(
                0.0,
                min(1.0, float(score)),
            )
        except (TypeError, ValueError):
            relevance = 0.5

        published_at = self._parse_datetime(
            result.get("published_date")
        )

        return SourceItem(
            id=self._make_id(url, title),
            title=title,
            url=url,
            canonical_url=url,
            publisher=self._publisher_from_url(url),
            source_type="news",
            published_at=published_at,
            summary=summary,
            text=full_text,
            relevance=relevance,
            metadata={
                "provider": "tavily",
                "query": query,
                "tavily_score": score,
                "raw_content_available": full_text is not None,
            },
        )

    async def search(
        self,
        query: str,
        *,
        start_date: str | None = None,
    ) -> list[SourceItem]:
        if not query or not query.strip():
            return []

        if not self.api_key:
            raise RuntimeError(
                "TAVILY_API_KEY nincs beállítva."
            )

        search_kwargs = {
            "search_depth": self.search_depth,
            "topic": self.topic,
            "max_results": self.max_results,
            "include_answer": False,
            "include_raw_content": True,
            "include_images": False,
            "exclude_domains": ["tavily.com"],
        }

        if start_date:
            search_kwargs["start_date"] = start_date

        async with self._semaphore:
            response = await self.client.search(
                query=query.strip(),
                **search_kwargs,
            )

        items = []

        for result in response.get("results", []):
            item = self._to_source_item(
                result=result,
                query=query,
            )

            if item is not None:
                items.append(item)

        return items
