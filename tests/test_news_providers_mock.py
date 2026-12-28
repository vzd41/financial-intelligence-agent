import asyncio
from datetime import date, datetime, timezone

from app.schemas import InstrumentProfile, IdentityStatus
from app.provider_adapters.news_adapters.yahoo_news_provider import (
    YahooNewsProvider,
)
from app.provider_adapters.news_adapters.finnhub_news_provider import (
    FinnhubNewsProvider,
)


TEST_DATE = date(2025, 1, 15)


def create_instrument():
    return InstrumentProfile(
        identity_status=IdentityStatus.CONFIRMED,
        input_identifier="MSFT",
        ticker="MSFT",
        identifiers={
            "yahoo_symbol": "MSFT",
            "finnhub_symbol": "MSFT.US",
        },
    )


def test_yahoo_news_provider(monkeypatch):
    provider = YahooNewsProvider(max_results=10)

    mock_articles = [
        {
            "id": "yahoo-1",
            "content": {
                "title": "Microsoft announces new AI features",
                "summary": "Microsoft expands its AI offering.",
                "pubDate": "2025-01-15T10:00:00Z",
                "provider": {
                    "displayName": "Reuters"
                },
                "canonicalUrl": {
                    "url": "https://example.com/microsoft-news"
                },
                "contentType": "STORY",
            },
        },
        {
            "id": "yahoo-2",
            "content": {
                "title": "Old Microsoft news",
                "pubDate": "2024-12-01T10:00:00Z",
            },
        },
    ]

    requested_tickers = []

    def mock_fetch_news(ticker):
        requested_tickers.append(ticker)
        return mock_articles

    monkeypatch.setattr(
        provider,
        "_fetch_news_sync",
        mock_fetch_news,
    )

    result = asyncio.run(
        provider.get_news(
            create_instrument(),
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 31),
        )
    )

    assert requested_tickers == ["MSFT"]
    assert len(result) == 1

    item = result[0]

    assert item.title == "Microsoft announces new AI features"
    assert item.publisher == "Reuters"
    assert item.url == "https://example.com/microsoft-news"
    assert item.metadata["provider"] == "yahoo"
    assert item.metadata["ticker"] == "MSFT"
    assert item.published_at.date() == TEST_DATE


def test_finnhub_news_provider():
    class MockFinnhubSDK:
        def __init__(self):
            self.requested_symbol = None
            self.requested_start = None
            self.requested_end = None

        async def company_news(self, symbol, start=None, end=None):
            self.requested_symbol = symbol
            self.requested_start = start
            self.requested_end = end

            return [
                {
                    "id": 12345,
                    "headline": "Microsoft reports strong revenue growth",
                    "summary": "Revenue increased during the quarter.",
                    "url": "https://example.com/finnhub-news",
                    "source": "Financial Times",
                    "datetime": int(
                        datetime(
                            2025, 1, 15, 10, 0,
                            tzinfo=timezone.utc,
                        ).timestamp()
                    ),
                    "category": "company",
                    "related": "MSFT",
                },
                {
                    "id": 12346,
                    "headline": "Old Microsoft news",
                    "datetime": int(
                        datetime(
                            2024, 12, 1, 10, 0,
                            tzinfo=timezone.utc,
                        ).timestamp()
                    ),
                },
            ]

    mock_sdk = MockFinnhubSDK()
    provider = FinnhubNewsProvider(sdk=mock_sdk)

    result = asyncio.run(
        provider.get_news(
            create_instrument(),
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 31),
        )
    )

    assert mock_sdk.requested_symbol == "MSFT.US"
    assert mock_sdk.requested_start == date(2025, 1, 1)
    assert mock_sdk.requested_end == date(2025, 1, 31)

    assert len(result) == 1

    item = result[0]

    assert item.title == "Microsoft reports strong revenue growth"
    assert item.publisher == "Financial Times"
    assert item.url == "https://example.com/finnhub-news"
    assert item.metadata["provider"] == "finnhub"
    assert item.metadata["ticker"] == "MSFT.US"
    assert item.published_at.date() == TEST_DATE


# ------------------------------------------------------------------
# Yahoo – hibás és hiányos válaszok
# ------------------------------------------------------------------

def test_yahoo_skips_invalid_articles(monkeypatch):
    provider = YahooNewsProvider()

    mock_articles = [
        # Hiányzó cím
        {
            "id": "yahoo-1",
            "content": {
                "summary": "Missing title",
                "pubDate": "2025-01-15T10:00:00Z",
            },
        },
        # Hibás dátum
        {
            "id": "yahoo-2",
            "content": {
                "title": "Invalid date",
                "pubDate": "not-a-date",
            },
        },
        # Hiányzó dátum
        {
            "id": "yahoo-3",
            "content": {
                "title": "Missing date",
            },
        },
        # Érvényes hír, URL nélkül
        {
            "id": "yahoo-4",
            "content": {
                "title": "Valid Microsoft news",
                "summary": "Valid summary",
                "pubDate": "2025-01-15T10:00:00Z",
            },
        },
    ]

    monkeypatch.setattr(
        provider,
        "_fetch_news_sync",
        lambda ticker: mock_articles,
    )

    result = asyncio.run(
        provider.get_news(
            create_instrument(),
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 31),
        )
    )

    assert len(result) == 1
    assert result[0].title == "Valid Microsoft news"
    assert result[0].url is None


def test_yahoo_returns_empty_list_when_api_returns_no_articles(
    monkeypatch,
):
    provider = YahooNewsProvider()

    monkeypatch.setattr(
        provider,
        "_fetch_news_sync",
        lambda ticker: [],
    )

    result = asyncio.run(
        provider.get_news(
            create_instrument(),
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 31),
        )
    )

    assert result == []


def test_yahoo_propagates_api_exception(monkeypatch):
    provider = YahooNewsProvider()

    def mock_fetch_news(ticker):
        raise RuntimeError("Yahoo API unavailable")

    monkeypatch.setattr(
        provider,
        "_fetch_news_sync",
        mock_fetch_news,
    )

    try:
        asyncio.run(
            provider.get_news(
                create_instrument(),
                start_date=date(2025, 1, 1),
                end_date=date(2025, 1, 31),
            )
        )
        assert False, "Expected RuntimeError"

    except RuntimeError as exc:
        assert str(exc) == "Yahoo API unavailable"


# ------------------------------------------------------------------
# Finnhub – hibás és hiányos válaszok
# ------------------------------------------------------------------

def test_finnhub_skips_invalid_articles():
    class MockFinnhubSDK:
        async def company_news(self, symbol, start=None, end=None):
            return [
                # Hiányzó cím
                {
                    "id": 1,
                    "summary": "Missing headline",
                    "datetime": 1736935200,
                },
                # Hibás dátum
                {
                    "id": 2,
                    "headline": "Invalid date",
                    "datetime": "not-a-timestamp",
                },
                # Hiányzó dátum
                {
                    "id": 3,
                    "headline": "Missing date",
                },
                # Érvényes hír, URL nélkül
                {
                    "id": 4,
                    "headline": "Valid Microsoft news",
                    "summary": "Valid summary",
                    "source": "Reuters",
                    "datetime": 1736935200,
                },
            ]

    provider = FinnhubNewsProvider(sdk=MockFinnhubSDK())

    result = asyncio.run(
        provider.get_news(
            create_instrument(),
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 31),
        )
    )

    assert len(result) == 1
    assert result[0].title == "Valid Microsoft news"
    assert result[0].url is None
    assert result[0].publisher == "Reuters"


def test_finnhub_returns_empty_list_when_api_returns_no_articles():
    class MockFinnhubSDK:
        async def company_news(self, symbol, start=None, end=None):
            return []

    provider = FinnhubNewsProvider(sdk=MockFinnhubSDK())

    result = asyncio.run(
        provider.get_news(
            create_instrument(),
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 31),
        )
    )

    assert result == []


def test_finnhub_propagates_api_exception():
    class MockFinnhubSDK:
        async def company_news(self, symbol, start=None, end=None):
            raise RuntimeError("Finnhub API unavailable")

    provider = FinnhubNewsProvider(sdk=MockFinnhubSDK())

    try:
        asyncio.run(
            provider.get_news(
                create_instrument(),
                start_date=date(2025, 1, 1),
                end_date=date(2025, 1, 31),
            )
        )
        assert False, "Expected RuntimeError"

    except RuntimeError as exc:
        assert str(exc) == "Finnhub API unavailable"