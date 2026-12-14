from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from app.providers import FinnhubFinanceProvider
from app.schemas import (
    AssetType,
    IdentityStatus,
    InstrumentProfile,
    MarketData,
    SecurityInput,
)


@pytest.fixture
def sdk():
    """Finnhub SDK mock, valódi API-hívások nélkül."""
    mock = AsyncMock()
    return mock


@pytest.fixture
def provider(sdk):
    return FinnhubFinanceProvider(sdk=sdk)


# ---------------------------------------------------------
# Instrumentum azonosítása
# ---------------------------------------------------------

@pytest.mark.asyncio
async def test_resolve_exact_ticker_match(provider, sdk):
    sdk.search_instrument.return_value = [
        {
            "symbol": "AAPL",
            "displaySymbol": "AAPL",
            "description": "Apple Inc.",
            "type": "Common Stock",
        }
    ]

    sdk.company_profile2.return_value = {
        "ticker": "AAPL",
        "name": "Apple Inc.",
        "exchange": "NASDAQ",
        "currency": "USD",
        "country": "US",
        "isin": "US0378331005",
        "finnhubIndustry": "Technology",
    }

    result = await provider.resolve(
        SecurityInput(identifier="AAPL")
    )

    assert isinstance(result, InstrumentProfile)
    assert result.identity_status == IdentityStatus.CONFIRMED
    assert result.ticker == "AAPL"
    assert result.canonical_name == "Apple Inc."
    assert result.isin == "US0378331005"
    assert result.asset_type == AssetType.EQUITY
    assert result.currency == "USD"
    assert result.sector == "Technology"


@pytest.mark.asyncio
async def test_resolve_not_found(provider, sdk):
    sdk.search_instrument.return_value = []

    result = await provider.resolve(
        SecurityInput(identifier="UNKNOWN")
    )

    assert result.identity_status == IdentityStatus.NOT_FOUND
    assert result.ticker is None
    assert result.identity_confidence == 0


@pytest.mark.asyncio
async def test_resolve_ambiguous_candidates(provider, sdk):
    sdk.search_instrument.return_value = [
        {
            "symbol": "ABC",
            "description": "Company ABC",
            "type": "Common Stock",
        },
        {
            "symbol": "ABC.L",
            "description": "Company ABC London",
            "type": "Common Stock",
        },
    ]


    result = await provider.resolve(
        SecurityInput(identifier="Company")
    )

    assert result.identity_status == IdentityStatus.AMBIGUOUS
    assert result.ticker is None
    assert len(result.attributes["finnhub_candidates"]) == 2


@pytest.mark.asyncio
async def test_resolve_unique_search_candidate(provider, sdk):
    sdk.search_instrument.return_value = [
        {
            "symbol": "MSFT",
            "description": "Microsoft Corporation",
            "type": "Common Stock",
        }
    ]

    sdk.company_profile2.return_value = {
        "ticker": "MSFT",
        "name": "Microsoft Corporation",
        "currency": "USD",
        "exchange": "NASDAQ",
    }

    result = await provider.resolve(
        SecurityInput(identifier="Microsoft")
    )

    assert result.identity_status == IdentityStatus.CONFIRMED
    assert result.ticker == "MSFT"


@pytest.mark.asyncio
async def test_resolve_missing_symbol(provider, sdk):
    sdk.search_instrument.return_value = [
        {
            "description": "Invalid result",
            "type": "Common Stock",
        }
    ]

    result = await provider.resolve(
        SecurityInput(identifier="INVALID")
    )

    assert result.identity_status == IdentityStatus.NOT_FOUND


# ---------------------------------------------------------
# Instrumentumtípus leképezése
# ---------------------------------------------------------

@pytest.mark.parametrize(
    ("finnhub_type", "expected"),
    [
        ("Common Stock", AssetType.EQUITY),
        ("ETF", AssetType.ETF),
        ("Bond", AssetType.BOND),
        ("Fund", AssetType.FUND),
        ("Unknown Type", AssetType.OTHER),
    ],
)
def test_asset_type_mapping(provider, finnhub_type, expected):
    result = provider._asset_type({"type": finnhub_type})

    assert result == expected


# ---------------------------------------------------------
# Piaci adatok leképezése
# ---------------------------------------------------------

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


@pytest.mark.asyncio
async def test_market_data_mapping(provider, sdk, instrument):
    timestamp = 1760000000

    sdk.quote.return_value = {
        "symbol": "AAPL",
        "price": 250.0,
        "timestamp": timestamp,
    }

    sdk.basic_financials.return_value = {
        "metric": {
            "marketCapitalization": 3000000,
            "10DayAverageTradingVolume": 50000000,
            "peTTM": 30.0,
            "pbAnnual": 45.0,
            "epsTTM": 8.5,
            "roeTTM": 1.5,
            "dividendYieldIndicatedAnnual": 0.5,
        }
    }

    result = await provider.market_data(instrument)

    assert isinstance(result, MarketData)
    assert result.instrument_id == "AAPL"

    assert result.price.value == 250.0
    assert result.price.currency == "USD"
    assert result.price.source_name == "Finnhub"

    assert result.market_cap.value == 3_000_000_000_000
    assert result.average_daily_volume.value == 50_000_000

    assert result.pe_ratio.value == 30.0
    assert result.pb_ratio.value == 45.0
    assert result.eps.value == 8.5
    assert result.roe.value == 1.5
    assert result.dividend_yield.value == 0.5

    assert result.price.as_of == datetime.fromtimestamp(
        timestamp,
        tz=timezone.utc,
    )

    assert result.warnings == []


@pytest.mark.asyncio
async def test_market_data_missing_values(provider, sdk, instrument):
    sdk.quote.return_value = None
    sdk.basic_financials.return_value = {"metric": {}}

    result = await provider.market_data(instrument)

    assert result.price is None
    assert result.market_cap is None
    assert result.pe_ratio is None
    assert result.eps is None
    assert result.warnings == []


@pytest.mark.asyncio
async def test_market_data_quote_error(provider, sdk, instrument):
    sdk.quote.side_effect = RuntimeError("Quote unavailable")

    sdk.basic_financials.return_value = {
        "metric": {
            "peTTM": 25.0,
        }
    }

    result = await provider.market_data(instrument)

    assert result.price is None
    assert result.pe_ratio.value == 25.0
    assert len(result.warnings) == 1
    assert "quote" in result.warnings[0].lower()


@pytest.mark.asyncio
async def test_market_data_financials_error(provider, sdk, instrument):
    sdk.quote.return_value = {
        "symbol": "AAPL",
        "price": 250.0,
        "timestamp": None,
    }

    sdk.basic_financials.side_effect = RuntimeError(
        "Financial data unavailable"
    )

    result = await provider.market_data(instrument)

    assert result.price.value == 250.0
    assert result.market_cap is None
    assert len(result.warnings) == 1
    assert "fundamentális" in result.warnings[0].lower()


@pytest.mark.asyncio
async def test_market_data_without_ticker(provider, sdk):
    instrument_without_ticker = InstrumentProfile(
        identity_status=IdentityStatus.NOT_FOUND,
        input_identifier="UNKNOWN",
        asset_type=AssetType.UNKNOWN,
    )

    result = await provider.market_data(instrument_without_ticker)

    assert result.instrument_id == "UNKNOWN"
    assert result.price is None
    assert result.warnings

    sdk.quote.assert_not_called()
    sdk.basic_financials.assert_not_called()


# ---------------------------------------------------------
# Segédfüggvények
# ---------------------------------------------------------

@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (10, 10.0),
        ("12.5", 12.5),
        (None, None),
        ("invalid", None),
        (True, None),
    ],
)
def test_to_float(provider, value, expected):
    assert provider._to_float(value) == expected
