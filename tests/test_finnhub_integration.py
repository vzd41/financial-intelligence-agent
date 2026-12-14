
import os

import pytest

from app.providers import FinnhubFinanceProvider
from app.schemas import IdentityStatus, SecurityInput
from app.provider_adapters.finance_adapters.finnhub_sdk_provider import (
    FinnhubAuthenticationError,
    FinnhubPlanAccessError,
    FinnhubRateLimitError,
)


pytestmark = pytest.mark.asyncio


def get_provider():
    """Valódi Finnhub SDK példány létrehozása."""
    if not os.getenv("FINNHUB_API_KEY"):
        pytest.skip("FINNHUB_API_KEY nincs beállítva.")

    return FinnhubFinanceProvider()


async def test_finnhub_api_authentication():
    provider = get_provider()

    try:
        result = await provider.sdk.healthcheck()

        assert result["provider"] == "finnhub"
        assert result["status"] in {"ok", "no_data"}

    except FinnhubAuthenticationError:
        pytest.fail("A Finnhub API-kulcs érvénytelen.")

    finally:
        await provider.sdk.close()


async def test_finnhub_instrument_search():
    provider = get_provider()

    try:
        candidates = await provider.sdk.search_instrument("AAPL")

        assert isinstance(candidates, list)
        assert candidates, "A Finnhub nem adott vissza találatot."

        assert any(
            item.get("symbol") == "AAPL"
            for item in candidates
        )

    finally:
        await provider.sdk.close()


async def test_finnhub_company_profile():
    provider = get_provider()

    try:
        profile = await provider.sdk.company_profile(symbol="AAPL")

        assert isinstance(profile, dict)
        assert profile.get("ticker") == "AAPL"
        assert profile.get("name")

    except FinnhubPlanAccessError:
        pytest.skip("A company_profile végpont nem elérhető az előfizetésben.")

    finally:
        await provider.sdk.close()


async def test_finnhub_company_profile2():
    provider = get_provider()

    try:
        profile = await provider.sdk.company_profile2("AAPL")

        assert isinstance(profile, dict)
        assert profile.get("ticker") == "AAPL"
        assert profile.get("name")

    except FinnhubPlanAccessError:
        pytest.skip("A company_profile végpont nem elérhető az előfizetésben.")

    finally:
        await provider.sdk.close()


async def test_finnhub_quote():
    provider = get_provider()

    try:
        quote = await provider.sdk.quote("AAPL")

        assert quote is not None
        assert quote["symbol"] == "AAPL"
        assert isinstance(quote["price"], (int, float))
        assert quote["price"] > 0

    finally:
        await provider.sdk.close()


async def test_finnhub_basic_financials():
    provider = get_provider()

    try:
        result = await provider.sdk.basic_financials("AAPL")

        assert isinstance(result, dict)
        assert isinstance(result.get("metric"), dict)

    except FinnhubPlanAccessError:
        pytest.skip("A basic_financials végpont nem elérhető az előfizetésben.")

    finally:
        await provider.sdk.close()


async def test_finnhub_finance_provider_resolve():
    provider = get_provider()

    try:
        result = await provider.resolve(
            SecurityInput(identifier="AAPL")
        )

        assert result.identity_status == IdentityStatus.CONFIRMED
        assert result.ticker == "AAPL"
        assert result.canonical_name

    finally:
        await provider.sdk.close()


async def test_finnhub_finance_provider_market_data():
    provider = get_provider()

    try:
        profile = await provider.resolve(
            SecurityInput(identifier="AAPL")
        )

        assert profile.identity_status == IdentityStatus.CONFIRMED

        market_data = await provider.market_data(profile)

        assert market_data.instrument_id == "AAPL"

        # Az árfolyamnak rendelkezésre kell állnia.
        assert market_data.price is not None
        assert market_data.price.value > 0

        # A hiányzó fundamentális mezők önmagukban nem hibák.
        assert isinstance(market_data.warnings, list)

    finally:
        await provider.sdk.close()
