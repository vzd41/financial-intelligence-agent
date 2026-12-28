from datetime import date, datetime, timezone

from app.graph import _filter_news_by_published_date
from app.schemas import SourceItem


def test_filter_news_by_published_date():
    items = [
        # Érvényes, 30 napon belüli cikk
        SourceItem(
            id="1",
            title="Recent news",
            published_at=datetime(
                2026, 12, 15, tzinfo=timezone.utc
            ),
        ),

        # 30 napnál régebbi cikk
        SourceItem(
            id="2",
            title="Old news",
            published_at=datetime(
                2026, 11, 20, tzinfo=timezone.utc
            ),
        ),

        # Ismeretlen publikálási dátum
        SourceItem(
            id="3",
            title="Unknown date news",
            published_at=None,
        ),

        # Jövőbeli publikálási dátum
        SourceItem(
            id="4",
            title="Future news",
            published_at=datetime(
                2026, 12, 29, tzinfo=timezone.utc
            ),
        ),
    ]

    result, missing, outside = _filter_news_by_published_date(
        items,
        start_date=date(2026, 11, 28),
        end_date=date(2026, 12, 28),
    )

    assert len(result) == 1
    assert result[0].title == "Recent news"

    assert missing == 1
    assert outside == 2