
import asyncio

from tavily import AsyncTavilyClient

from app.config import settings
from app.schemas import SourceItem


class TavilyExtractProvider:
    BATCH_SIZE = 20

    def __init__(
        self,
        api_key: str | None = None,
        *,
        extract_depth: str = "basic",
        timeout: float = 60.0,
    ):
        self.api_key = api_key or settings.tavily_api_key

        self.client = AsyncTavilyClient(
            api_key=self.api_key or None
        )

        self.extract_depth = extract_depth
        self.timeout = timeout

        self._semaphore = asyncio.Semaphore(
            settings.search_max_concurrency
        )

    @staticmethod
    def _normalize_url(url: str) -> str:
        return url.strip().rstrip("/").lower()

    async def _extract_batch(
        self,
        items: list[SourceItem],
    ) -> dict[str, dict]:
        urls = [
            item.url
            for item in items
            if item.url
        ]

        if not urls:
            return {
                "extracted": {},
                "failed": {},
            }

        async with self._semaphore:
            response = await self.client.extract(
                urls=urls,
                extract_depth=self.extract_depth,
                format="markdown",
                timeout=self.timeout,
            )

        extracted = {}

        for result in response.get("results", []):
            url = result.get("url")
            if not url:
                continue

            extracted[self._normalize_url(url)] = result

        failed = {}

        for result in response.get("failed_results", []):
            url = result.get("url")
            if url:
                failed[self._normalize_url(url)] = (
                    result.get("error", "Unknown extraction error")
                )

        return {
            "extracted": extracted,
            "failed": failed,
        }


    async def extract(
        self,
        items: list[SourceItem],
    ) -> list[SourceItem]:
        """
        A megadott SourceItem objektumok teljes szövegének lekérése.

        A sikertelen URL-ek eredeti SourceItem objektumai is megmaradnak.
        """
        if not self.api_key:
            raise RuntimeError(
                "TAVILY_API_KEY nincs beállítva."
            )

        candidates = [
            item for item in items
            if item.url
        ]

        if not candidates:
            return items

        extracted_by_url = {}
        failed_by_url = {}

        for start in range(0, len(candidates), self.BATCH_SIZE):
            batch = candidates[
                start:start + self.BATCH_SIZE
            ]

            try:
                result = await self._extract_batch(batch)

                extracted_by_url.update(
                    result["extracted"]
                )

                failed_by_url.update(
                    result["failed"]
                )

            except Exception as exc:
                # Egy hibás batch ne állítsa le az egész kutatást.
                for item in batch:
                    failed_by_url[
                        self._normalize_url(item.url)
                    ] = str(exc)

        enriched_items = []

        for item in items:
            if not item.url:
                enriched_items.append(item)
                continue

            normalized_url = self._normalize_url(item.url)

            extracted = extracted_by_url.get(
                normalized_url
            )

            if extracted:
                full_text = extracted.get("raw_content")

                metadata = {
                    **item.metadata,
                    "extract_provider": "tavily",
                    "extract_success": bool(full_text),
                }

                enriched_items.append(
                    item.model_copy(
                        update={
                            "text": full_text or item.text,
                            "metadata": metadata,
                        }
                    )
                )

            elif normalized_url in failed_by_url:
                metadata = {
                    **item.metadata,
                    "extract_provider": "tavily",
                    "extract_success": False,
                    "extract_error": failed_by_url[
                        normalized_url
                    ],
                }

                enriched_items.append(
                    item.model_copy(
                        update={"metadata": metadata}
                    )
                )

            else:
                enriched_items.append(item)

        return enriched_items
