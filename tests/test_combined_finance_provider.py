
from unittest.mock import AsyncMock

import pytest

from app.providers import CombinedFinanceProvider
from app.schemas import (
    AssetType,
    IdentityStatus,
    InstrumentProfile,
    MarketData,
    DataPoint,
    SecurityInput,
)


@pytest.fixture
def instrument():
    return InstrumentProfile(
        identity_status=IdentityStatus.CONFIRMED,
        input_identifier="AAPL",
        canonical_name="Apple Inc.",
        ticker="AAPL",
        currency="USD",
        asset_type=AssetType.EQUITY,
        identity_confidence=0.9,
    )


@pytest.fixture
def finnhub():
    return AsyncMock()


@pytest.fixture
def yahoo():
    return AsyncMock()


@pytest.fixture
def provider(finnhub, yahoo):
    return CombinedFinanceProvider(
        finnhub=finnhub,
        yahoo=yahoo,
    )


def confirmed_profile(
    ticker="AAPL",
    name="Apple Inc.",
):
    return InstrumentProfile(
        identity_status=IdentityStatus.CONFIRMED,
        input_identifier=ticker,
        canonical_name=name,
        ticker=ticker,
        currency="USD",
        asset_type=AssetType.EQUITY,
        identity_confidence=0.9,
        identifiers={"finnhub_symbol": ticker},
    )


def data_point(
    value,
    source,
    unit=None,
    currency="USD",
):
    return DataPoint(
        value=value,
        unit=unit,
        currency=currency,
        source_name=source,
    )


# ---------------------------------------------------------
# Instrumentumfeloldás
# ---------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_finnhub_primary(provider, finnhub, yahoo):
    """Sikeres Finnhub feloldás esetén Finnhub profil marad az alap."""

    primary = confirmed_profile()

    finnhub.resolve.return_value = primary
    yahoo.resolve.return_value = confirmed_profile()

    result = await provider.resolve(
        SecurityInput(identifier="AAPL")
    )

    assert result.ticker == "AAPL"
    assert result.canonical_name == "Apple Inc."

    finnhub.resolve.assert_awaited_once()
    yahoo.resolve.assert_awaited_once()


@pytest.mark.asyncio
async def test_resolve_finnhub_not_found_uses_yahoo(
    provider,
    finnhub,
    yahoo,
):
    """Finnhub NOT_FOUND esetén Yahoo fallback történik."""

    finnhub.resolve.return_value = InstrumentProfile(
        identity_status=IdentityStatus.NOT_FOUND,
        input_identifier="AAPL",
        asset_type=AssetType.UNKNOWN,
        identity_confidence=0,
    )

    yahoo.resolve.return_value = confirmed_profile()

    result = await provider.resolve(
        SecurityInput(identifier="AAPL")
    )

    assert result.identity_status == IdentityStatus.CONFIRMED
    assert result.ticker == "AAPL"

    yahoo.resolve.assert_awaited_once()


@pytest.mark.asyncio
async def test_resolve_finnhub_exception_uses_yahoo(
    provider,
    finnhub,
    yahoo,
):
    """Finnhub kivétel esetén Yahoo fallback történik."""

    finnhub.resolve.side_effect = RuntimeError(
        "Finnhub unavailable"
    )

    yahoo.resolve.return_value = confirmed_profile()

    result = await provider.resolve(
        SecurityInput(identifier="AAPL")
    )

    assert result.identity_status == IdentityStatus.CONFIRMED
    assert result.ticker == "AAPL"
    assert any(
        "Finnhub resolve hiba" in note
        for note in result.ambiguity_notes
    )


@pytest.mark.asyncio
async def test_resolve_finnhub_ambiguous_does_not_use_yahoo(
    provider,
    finnhub,
    yahoo,
):
    """Finnhub ambiguity esetén nem választunk automatikusan Yahoo-t."""

    ambiguous = InstrumentProfile(
        identity_status=IdentityStatus.AMBIGUOUS,
        input_identifier="ABC",
        asset_type=AssetType.UNKNOWN,
        identity_confidence=0,
        ambiguity_notes=["Multiple Finnhub candidates"],
    )

    finnhub.resolve.return_value = ambiguous

    result = await provider.resolve(
        SecurityInput(identifier="ABC")
    )

    assert result.identity_status == IdentityStatus.AMBIGUOUS
    yahoo.resolve.assert_not_awaited()


@pytest.mark.asyncio
async def test_resolve_yahoo_completes_missing_finnhub_fields(
    provider,
    finnhub,
    yahoo,
):
    """Azonos ticker esetén Yahoo kiegészítheti a hiányzó mezőket."""

    primary = confirmed_profile()
    primary.isin = None
    primary.exchange = None

    secondary = confirmed_profile()
    secondary.isin = "US0378331005"
    secondary.exchange = "NASDAQ"

    finnhub.resolve.return_value = primary
    yahoo.resolve.return_value = secondary

    result = await provider.resolve(
        SecurityInput(identifier="AAPL")
    )

    assert result.ticker == "AAPL"
    assert result.isin == "US0378331005"
    assert result.exchange == "NASDAQ"

    assert result.identifiers["finnhub_symbol"] == "AAPL"


@pytest.mark.asyncio
async def test_resolve_does_not_merge_different_tickers(
    provider,
    finnhub,
    yahoo,
):
    """Eltérő ticker esetén Yahoo profil nem egészítheti ki a Finnhubot."""

    primary = confirmed_profile("AAPL")
    secondary = confirmed_profile("AAPL.L", "Apple London")

    finnhub.resolve.return_value = primary
    yahoo.resolve.return_value = secondary

    result = await provider.resolve(
        SecurityInput(identifier="AAPL")
    )

    assert result.ticker == "AAPL"
    assert result.canonical_name == "Apple Inc."
    assert result.isin is None


@pytest.mark.asyncio
async def test_resolve_both_not_found_returns_finnhub_result(
    provider,
    finnhub,
    yahoo,
):
    """Ha mindkét provider NOT_FOUND eredményt ad, Finnhub eredmény marad."""

    primary = InstrumentProfile(
        identity_status=IdentityStatus.NOT_FOUND,
        input_identifier="UNKNOWN",
        asset_type=AssetType.UNKNOWN,
        identity_confidence=0,
    )

    secondary = InstrumentProfile(
        identity_status=IdentityStatus.NOT_FOUND,
        input_identifier="UNKNOWN",
        asset_type=AssetType.UNKNOWN,
        identity_confidence=0,
    )

    finnhub.resolve.return_value = primary
    yahoo.resolve.return_value = secondary

    result = await provider.resolve(
        SecurityInput(identifier="UNKNOWN")
    )

    assert result.identity_status == IdentityStatus.NOT_FOUND


# ---------------------------------------------------------
# Market data összeolvasztás
# ---------------------------------------------------------


@pytest.mark.asyncio
async def test_market_data_merges_finnhub_and_yahoo(
    provider,
    finnhub,
    yahoo,
    instrument,
):
    """Finnhub az elsődleges, Yahoo a hiányzó mezőket tölti ki."""

    finnhub.market_data.return_value = MarketData(
        instrument_id="AAPL",
        price=data_point(250.0, "Finnhub"),
        market_cap=data_point(3_000_000_000_000, "Finnhub"),
        pe_ratio=None,
        eps=data_point(8.5, "Finnhub"),
        warnings=[],
    )

    yahoo.market_data.return_value = MarketData(
        instrument_id="AAPL",
        price=data_point(251.0, "Yahoo Finance"),
        market_cap=None,
        pe_ratio=data_point(30.0, "Yahoo Finance"),
        eps=data_point(8.0, "Yahoo Finance"),
        warnings=[],
    )

    result = await provider.market_data(instrument)

    assert result.price.value == 250.0
    assert result.price.source_name == "Finnhub"

    assert result.market_cap.value == 3_000_000_000_000
    assert result.market_cap.source_name == "Finnhub"

    assert result.pe_ratio.value == 30.0
    assert result.pe_ratio.source_name == "Yahoo Finance"

    assert result.eps.value == 8.5
    assert result.eps.source_name == "Finnhub"


@pytest.mark.asyncio
async def test_market_data_preserves_yahoo_datapoint_metadata(
    provider,
    finnhub,
    yahoo,
    instrument,
):
    """A Yahoo DataPoint teljes metaadata átkerül, ha Finnhubnál hiányzik."""

    yahoo_point = DataPoint(
        value=30.0,
        unit="ratio",
        currency="USD",
        source_name="Yahoo Finance",
        quality_note="Yahoo fallback value",
    )

    finnhub.market_data.return_value = MarketData(
        instrument_id="AAPL",
    )

    yahoo.market_data.return_value = MarketData(
        instrument_id="AAPL",
        pe_ratio=yahoo_point,
    )

    result = await provider.market_data(instrument)

    assert result.pe_ratio == yahoo_point
    assert result.pe_ratio.quality_note == "Yahoo fallback value"
    assert result.pe_ratio.source_name == "Yahoo Finance"


@pytest.mark.asyncio
async def test_market_data_finnhub_failure_uses_yahoo(
    provider,
    finnhub,
    yahoo,
    instrument,
):
    """Finnhub hiba esetén a Yahoo adatok megmaradnak."""

    finnhub.market_data.side_effect = RuntimeError(
        "Finnhub unavailable"
    )

    yahoo.market_data.return_value = MarketData(
        instrument_id="AAPL",
        price=data_point(250.0, "Yahoo Finance"),
        pe_ratio=data_point(30.0, "Yahoo Finance"),
    )

    result = await provider.market_data(instrument)

    assert result.price.value == 250.0
    assert result.price.source_name == "Yahoo Finance"

    assert any(
        "Finnhub market_data hiba" in warning
        for warning in result.warnings
    )


@pytest.mark.asyncio
async def test_market_data_yahoo_failure_keeps_finnhub(
    provider,
    finnhub,
    yahoo,
    instrument,
):
    """Yahoo hiba esetén a Finnhub adatok megmaradnak."""

    finnhub.market_data.return_value = MarketData(
        instrument_id="AAPL",
        price=data_point(250.0, "Finnhub"),
    )

    yahoo.market_data.side_effect = RuntimeError(
        "Yahoo unavailable"
    )

    result = await provider.market_data(instrument)

    assert result.price.value == 250.0
    assert result.price.source_name == "Finnhub"

    assert any(
        "Yahoo market_data hiba" in warning
        for warning in result.warnings
    )


@pytest.mark.asyncio
async def test_market_data_both_fail_returns_warnings(
    provider,
    finnhub,
    yahoo,
    instrument,
):
    """Mindkét provider hibája esetén figyelmeztetések jönnek vissza."""

    finnhub.market_data.side_effect = RuntimeError(
        "Finnhub unavailable"
    )

    yahoo.market_data.side_effect = RuntimeError(
        "Yahoo unavailable"
    )

    result = await provider.market_data(instrument)

    assert result.instrument_id == "AAPL"
    assert result.price is None

    assert len(result.warnings) == 2


@pytest.mark.asyncio
async def test_market_data_combines_provider_warnings(
    provider,
    finnhub,
    yahoo,
    instrument,
):
    """A két provider warnings listája összeadódik és deduplikálódik."""

    finnhub.market_data.return_value = MarketData(
        instrument_id="AAPL",
        warnings=["Missing fundamentals"],
    )

    yahoo.market_data.return_value = MarketData(
        instrument_id="AAPL",
        warnings=[
            "Missing fundamentals",
            "Yahoo data incomplete",
        ],
    )

    result = await provider.market_data(instrument)

    assert result.warnings == [
        "Missing fundamentals",
        "Yahoo data incomplete",
    ]


@pytest.mark.asyncio
async def test_market_data_both_providers_are_called(
    provider,
    finnhub,
    yahoo,
    instrument,
):
    """Mindkét provider lekérdezése megtörténik."""

    finnhub.market_data.return_value = MarketData(
        instrument_id="AAPL",
    )

    yahoo.market_data.return_value = MarketData(
        instrument_id="AAPL",
    )

    await provider.market_data(instrument)

    finnhub.market_data.assert_awaited_once_with(instrument)
    yahoo.market_data.assert_awaited_once_with(instrument)
