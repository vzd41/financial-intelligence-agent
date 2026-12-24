import pytest

from app import graph
from app.schemas import (
    AssetType,
    IdentityStatus,
    InstrumentProfile,
    NewsAnalysis,
    SecurityInput,
)


class FakeChain:
    """Az LLM-et helyettesíti, hogy csak a hírkeresést teszteljük."""

    async def ainvoke(self, messages):
        return NewsAnalysis(
            overall_sentiment=0,
            news_sentiment=0,
            limitations=["LLM analysis skipped in integration test."],
        )


class FakeLLM:
    def with_structured_output(self, schema):
        return FakeChain()


@pytest.mark.asyncio
async def test_news_search_reaches_tavily(monkeypatch):
    # A Tavily API-kulcs szükséges.
    if not graph.settings.tavily_api_key:
        pytest.skip("TAVILY_API_KEY nincs beállítva.")

    # Az LLM-et helyettesítjük, a Tavily keresés valódi marad.
    monkeypatch.setattr(graph, "llm", FakeLLM())

    request = SecurityInput(
        identifier="MSFT",
        lookback_days=30,
    )

    instrument = InstrumentProfile(
        identity_status=IdentityStatus.CONFIRMED,
        input_identifier="MSFT",
        canonical_name="Microsoft Corporation",
        ticker="MSFT",
        issuer="Microsoft Corporation",
        asset_type=AssetType.EQUITY,
        identity_confidence=0.99,
        sector="Technology",
    )

    state = {
        "request": request.model_dump(mode="json"),
        "instrument": instrument.model_dump(mode="json"),
    }

    result = await graph.collect_news(state)

    assert result["current_stage"] == "news_analyzed"
    assert "news_analysis" in result
    assert "source_items" in result
    assert all(
        "tavily.com" not in (item["url"] or "").lower()
        for item in result["source_items"]
    )

    print(f"\nTalált hírek: {len(result['source_items'])}")

    for item in result["source_items"]:
        print(f"\nTITLE: {item['title']}")
        print(f"PUBLISHER: {item['publisher']}")
        print(f"URL: {item['url']}")
        print(f"SUMMARY: {(item['summary'] or '')[:300]}")
        print(f"RAW CONTENT LENGTH: {len(item['text'] or '')}")