import asyncio

from app.provider_adapters.search_adapters.tavily_search_provider import (
    TavilySearchProvider,
)


async def main():
    provider = TavilySearchProvider(max_results=3)

    results = await provider.search(
        "Apple stock latest financial news",
        source_classes=["news"],
    )

    print(f"\nTalálatok száma: {len(results)}\n")

    for item in results:
        print(f"Title: {item.title}")
        print(f"Publisher: {item.publisher}")
        print(f"URL: {item.url}")
        print(f"Published: {item.published_at}")
        print(f"Summary: {(item.summary or '')[:200]}")
        print(
            f"Full text available: {item.text is not None}"
        )
        print("-" * 60)


if __name__ == "__main__":
    asyncio.run(main())