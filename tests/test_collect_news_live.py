
import pytest

from app import graph
from app.schemas import (
    AssetType,
    IdentityStatus,
    InstrumentProfile,
    NewsAnalysis,
    SecurityInput,
)


@pytest.mark.asyncio
async def test_collect_news_live_end_to_end():
    """
    Éles integrációs teszt:
    - valódi Tavily keresés
    - valódi Gemini relevanciaszűrés
    - valódi Gemini NewsAnalysis
    """

    # --------------------------------------------------
    # 1. API kulcsok ellenőrzése
    # --------------------------------------------------

    assert graph.settings.tavily_api_key, (
        "TAVILY_API_KEY nincs beállítva."
    )

    assert graph.settings.google_api_key, (
        "GOOGLE_API_KEY nincs beállítva."
    )

    # --------------------------------------------------
    # 2. Tesztinstrumentum és request
    # --------------------------------------------------

    request = SecurityInput(
        identifier="AAPL",
        lookback_days=30,
        language="en",
    )

    instrument = InstrumentProfile(
        identity_status=IdentityStatus.CONFIRMED,
        input_identifier="AAPL",
        canonical_name="Apple Inc.",
        ticker="AAPL",
        issuer="Apple Inc.",
        asset_type=AssetType.EQUITY,
        identity_confidence=0.99,
        sector="Technology",
        industry="Software",
    )

    state = {
        "request": request.model_dump(mode="json"),
        "instrument": instrument.model_dump(mode="json"),
    }

    # --------------------------------------------------
    # 3. Teljes collect_news workflow éles futtatása
    # --------------------------------------------------

    result = await graph.collect_news(state)

    # Encoding diagnostic: inspect the final SourceItem text.
    #for index, item in enumerate(result["source_items"]):
    #    print(f"\nSOURCE ITEM {index} - {item['title']}")
    #    print("TEXT ASCII:", ascii((item.get("text") or "")[:1000]))

    # --------------------------------------------------
    # 4. Alapvető workflow ellenőrzések
    # --------------------------------------------------

    assert result["current_stage"] == "news_analyzed"

    assert "source_items" in result
    assert "news_analysis" in result
    assert "errors" in result

    # A relevanciaszűrésnek legalább egy hírt ki kell
    # választania ahhoz, hogy a második LLM-hívás
    # is lefusson.
    assert result["source_items"], (
        "A relevanciaszűrés nem választott ki egyetlen hírt sem. "
        "A NewsAnalysis LLM-hívás így nem futott le."
    )

    # --------------------------------------------------
    # 5. A NewsAnalysis strukturált kimenetének ellenőrzése
    # --------------------------------------------------

    analysis = NewsAnalysis.model_validate(
        result["news_analysis"]
    )

    assert analysis.news_items, (
        "A NewsAnalysis nem tartalmaz feldolgozott híreket."
    )

    assert len(analysis.news_items) == len(
        result["source_items"]
    ), (
        "A NewsAnalysis hírei és a source_items eltérnek."
    )

    # --------------------------------------------------
    # 6. Relevanciaszűrés eredményének ellenőrzése
    # --------------------------------------------------

    excluded_domains = {
        domain.lower()
        for domain in graph.EXCLUDED_DOMAINS
    }

    for item in result["source_items"]:
        url = item.get("url") or item.get("canonical_url") or ""

        from urllib.parse import urlsplit

        hostname = (
            urlsplit(url).hostname or ""
        ).lower()

        assert not any(
            hostname == domain
            or hostname.endswith("." + domain)
            for domain in excluded_domains
        ), f"Kizárt domain került az eredménybe: {url}"

        path = urlsplit(url).path.lower()

        assert not any(
            pattern in path
            for pattern in graph.EXCLUDED_URL_PATTERNS
        ), f"Kizárt URL-minta került az eredménybe: {url}"

        content = "\n".join(
            part
            for part in (
                item.get("summary"),
                item.get("text"),
            )
            if part
        ).strip()

        assert len(content) >= 60, (
            f"Túl rövid tartalmú cikk került az eredménybe: "
            f"{item.get('title')}"
        )

    # --------------------------------------------------
    # 7. A két LLM-fázis eredményének kiírása
    # --------------------------------------------------

    print("\n========== LIVE NEWS TEST ==========")

    print(
        f"\nVégleges releváns hírek: "
        f"{len(result['source_items'])}"
    )

    print(
        f"NewsAnalysis confidence: "
        f"{analysis.confidence}"
    )

    print(
        f"News sentiment: "
        f"{analysis.news_sentiment}"
    )

    print(
        f"Overall sentiment: "
        f"{analysis.overall_sentiment}"
    )

    print("\n--- Releváns hírek ---")

    for index, item in enumerate(
        result["source_items"],
        start=1,
    ):
        print(f"\n{index}. {item['title']}")
        print(f"Publisher: {item['publisher']}")
        print(f"URL: {item['url']}")
        print(
            f"Raw content length: "
            f"{len(item.get('text') or '')}"
        )

    print("\n--- NewsAnalysis ---")

    print(
        analysis.model_dump_json(indent=2)
    )

    print("\n--- Workflow errors ---")

    for error in result["errors"]:
        print(error)

    print("\n========== TEST COMPLETED ==========")
