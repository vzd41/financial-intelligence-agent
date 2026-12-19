
import os
from datetime import datetime, timedelta, timezone

import pytest

from app.config import settings
from app.schemas import SecurityInput, IdentityStatus
from app.provider_adapters.finance_adapters.yahoo_finance_provider import (
    YahooFinanceProvider,
)
from app.provider_adapters.finance_adapters.finnhub_finance_provider import (
    FinnhubFinanceProvider,
)
from app.provider_adapters.search_adapters.tavily_search_provider import (
    TavilySearchProvider,
)
from app.provider_adapters.search_adapters.tavily_extract_provider import (
    TavilyExtractProvider,
)
from app.providers import PriorityFinanceProvider


@pytest.mark.asyncio
async def test_live_providers():
    """
    Éles integrációs teszt:
    1. Instrumentumazonosítás
    2. Piaci adatok lekérése
    3. Tavily hírek keresése
    4. Tavily cikkek Extract feldolgozása

    Nem futtat NewsAnalysis, Hypothesis vagy SignalAnalysis LLM-lépéseket.
    """

    required_keys = {
        "FINNHUB_API_KEY": settings.finnhub_api_key,
        "TAVILY_API_KEY": settings.tavily_api_key,
    }

    missing_keys = [
        name
        for name, value in required_keys.items()
        if not value
    ]

    if missing_keys:
        pytest.skip(
            "Hiányzó API-kulcsok: "
            + ", ".join(missing_keys)
        )

    identifier = os.getenv(
        "LIVE_TEST_IDENTIFIER",
        "DE0007164600",
    )

    lookback_days = int(
        os.getenv("LIVE_TEST_LOOKBACK_DAYS", "7")
    )

    # --------------------------------------------------
    # 1. PROVIDEREK
    # --------------------------------------------------

    yahoo = YahooFinanceProvider()
    finnhub = FinnhubFinanceProvider()

    # A projektben használt prioritási sorrend:
    # Yahoo elsődleges, Finnhub kiegészítő.
    finance = PriorityFinanceProvider([
        finnhub,
        yahoo,
    ])

    search = TavilySearchProvider(
        max_results=5,
        search_depth="basic",
        topic="news",
    )

    extract = TavilyExtractProvider(
        extract_depth="basic",
    )

    request = SecurityInput(
        identifier=identifier,
        lookback_days=lookback_days,
        include_social=False,
    )

    # --------------------------------------------------
    # 2. INSTRUMENTUMAZONOSÍTÁS
    # --------------------------------------------------

    profile = await finance.resolve(request)

    assert profile.identity_status == IdentityStatus.CONFIRMED, (
        f"Az instrumentum azonosítása nem sikerült: "
        f"{profile.model_dump_json(indent=2)}"
    )

    assert profile.ticker, (
        "A megerősített instrumentumhoz nincs ticker."
    )

    assert profile.canonical_name, (
        "A megerősített instrumentumhoz nincs név."
    )

    # --------------------------------------------------
    # 3. PIACI ADATOK
    # --------------------------------------------------

    market = await finance.market_data(profile)

    assert market.instrument_id, (
        "A piaci adatok nem tartalmaznak instrumentumazonosítót."
    )

    market_fields = [
        "price",
        "market_cap",
        "average_daily_volume",
        "pe_ratio",
        "pb_ratio",
        "eps",
        "roe",
        "dividend_yield",
        "aum",
        "ter",
    ]

    available_metrics = {
        field: getattr(market, field)
        for field in market_fields
        if (
            getattr(market, field) is not None
            and getattr(market, field).value is not None
        )
    }

    assert available_metrics, (
        "Egyik vizsgált piaci metrika sem érkezett vissza. "
        f"Warnings: {market.warnings}"
    )

    # --------------------------------------------------
    # 4. HÍREK KERESÉSE
    # --------------------------------------------------

    start_date = (
        datetime.now(timezone.utc)
        - timedelta(days=lookback_days)
    ).date().isoformat()

    query = (
        f'"{profile.canonical_name}" '
        f'"{profile.ticker}"'
    )

    news_items = await search.search(
        query,
        start_date=start_date,
        source_classes=[
            "news",
            "official",
            "analyst",
            "specialist",
        ],
    )

    assert news_items, (
        f"A Tavily nem adott vissza hírt. "
        f"Query: {query}"
    )

    assert all(item.url for item in news_items), (
        "Legalább egy keresési eredménynek nincs URL-je."
    )

    assert all(
        item.metadata.get("provider") == "tavily"
        for item in news_items
    ), "Nem minden keresési eredmény Tavily eredetű."

    # --------------------------------------------------
    # 5. CIKKEK TELJES SZÖVEGÉNEK LEKÉRÉSE
    # --------------------------------------------------

    extracted_items = await extract.extract(news_items)

    assert len(extracted_items) == len(news_items), (
        "Az Extract megváltoztatta a találatok számát."
    )

    extracted_count = sum(
        1
        for item in extracted_items
        if item.metadata.get("extract_success")
    )

    failed_count = sum(
        1
        for item in extracted_items
        if item.metadata.get("extract_success") is False
    )

    # --------------------------------------------------
    # 6. EREDMÉNYEK
    # --------------------------------------------------

    print("\n========== LIVE PROVIDER TEST ==========")

    print("\nINSTRUMENT")
    print(f"Input: {identifier}")
    print(f"Name: {profile.canonical_name}")
    print(f"Ticker: {profile.ticker}")
    print(f"ISIN: {profile.isin}")
    print(f"Exchange: {profile.exchange}")
    print(f"Currency: {profile.currency}")
    print(f"Asset type: {profile.asset_type}")
    print(f"Identity confidence: {profile.identity_confidence}")

    print("\nMARKET DATA")

    for field, point in available_metrics.items():
        print(
            f"{field}: {point.value} "
            f"{point.currency or point.unit or ''} "
            f"[{point.source_name}]"
        )

    print(f"Warnings: {market.warnings}")

    print("\nNEWS SEARCH")
    print(f"Query: {query}")
    print(f"Results: {len(news_items)}")

    for index, item in enumerate(extracted_items, start=1):
        print(f"\n{index}. {item.title}")
        print(f"Publisher: {item.publisher}")
        print(f"URL: {item.url}")
        print(f"Published: {item.published_at}")
        print(f"Summary: {(item.summary or '')[:300]}")
        print(
            "Extracted text length: "
            f"{len(item.text or '')}"
        )
        print(
            "Extract success: "
            f"{item.metadata.get('extract_success')}"
        )

    print("\nEXTRACT SUMMARY")
    print(f"Successful: {extracted_count}")
    print(f"Failed: {failed_count}")

    print("\n========================================")
