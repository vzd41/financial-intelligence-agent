from datetime import datetime, timedelta, timezone

from app.schemas import SourceItem
from app.graph import _deduplicate_source_items


PUBLISHED_AT = datetime(
    2026, 12, 27, 18, 23, 2,
    tzinfo=timezone.utc,
)


def test_deduplicate_yahoo_and_finnhub_same_article():
    yahoo_item = SourceItem(
        id="yahoo_123",
        title="Where Will Micron Stock Be in 5 Years?",
        url="https://www.fool.com/investing/article",
        publisher="Motley Fool",
        published_at=PUBLISHED_AT,
        summary="Short Yahoo summary.",
        metadata={
            "provider": "yahoo",
            "ticker": "AAPL",
        },
    )

    finnhub_item = SourceItem(
        id="finnhub_456",
        title="Where Will Micron Stock Be in 5 Years",
        url="https://finnhub.io/api/news?id=456",
        publisher="Yahoo",
        published_at=PUBLISHED_AT,
        summary="A longer Finnhub article summary with additional information.",
        metadata={
            "provider": "finnhub",
            "ticker": "AAPL",
        },
    )

    result = _deduplicate_source_items([
        yahoo_item,
        finnhub_item,
    ])

    assert len(result) == 1

    assert result[0].title == yahoo_item.title

    assert result[0].summary == finnhub_item.summary

    assert result[0].metadata["providers"] == [
        "finnhub",
        "yahoo",
    ]


def test_deduplicate_allows_small_publication_time_difference():
    yahoo_item = SourceItem(
        id="yahoo_1",
        title="Apple announces new product",
        url="https://example.com/yahoo",
        published_at=PUBLISHED_AT,
        metadata={"provider": "yahoo"},
    )

    finnhub_item = SourceItem(
        id="finnhub_1",
        title="Apple announces new product",
        url="https://finnhub.io/api/news?id=1",
        published_at=PUBLISHED_AT + timedelta(minutes=3),
        metadata={"provider": "finnhub"},
    )

    result = _deduplicate_source_items([
        yahoo_item,
        finnhub_item,
    ])

    assert len(result) == 1


def test_different_publication_times_are_not_merged():
    yahoo_item = SourceItem(
        id="yahoo_1",
        title="Apple announces new product",
        url="https://example.com/yahoo",
        published_at=PUBLISHED_AT,
        metadata={"provider": "yahoo"},
    )

    finnhub_item = SourceItem(
        id="finnhub_1",
        title="Apple announces new product",
        url="https://finnhub.io/api/news?id=1",
        published_at=PUBLISHED_AT + timedelta(minutes=10),
        metadata={"provider": "finnhub"},
    )

    result = _deduplicate_source_items([
        yahoo_item,
        finnhub_item,
    ])

    assert len(result) == 2


def test_same_provider_articles_are_not_cross_merged():
    first = SourceItem(
        id="yahoo_1",
        title="Apple announces new product",
        url="https://example.com/article-1",
        published_at=PUBLISHED_AT,
        metadata={"provider": "yahoo"},
    )

    second = SourceItem(
        id="yahoo_2",
        title="Apple announces new product",
        url="https://example.com/article-2",
        published_at=PUBLISHED_AT,
        metadata={"provider": "yahoo"},
    )

    result = _deduplicate_source_items([
        first,
        second,
    ])

    assert len(result) == 2


def test_articles_without_publication_date_are_not_cross_merged():
    yahoo_item = SourceItem(
        id="yahoo_1",
        title="Apple announces new product",
        url="https://example.com/yahoo",
        metadata={"provider": "yahoo"},
    )

    finnhub_item = SourceItem(
        id="finnhub_1",
        title="Apple announces new product",
        url="https://finnhub.io/api/news?id=1",
        metadata={"provider": "finnhub"},
    )

    result = _deduplicate_source_items([
        yahoo_item,
        finnhub_item,
    ])

    assert len(result) == 2