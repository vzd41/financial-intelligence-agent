import asyncio
from datetime import date
from dataclasses import dataclass
from typing import Protocol

from app.provider_adapters.finance_adapters.finnhub_finance_provider import FinnhubFinanceProvider
from app.provider_adapters.finance_adapters.yahoo_finance_provider import YahooFinanceProvider

from app.schemas import (
    SecurityInput,
    InstrumentProfile,
    MarketData,
    SourceItem,
    DataPoint,
    AssetType,
    IdentityStatus,
)



class SearchProvider(Protocol):
    async def search(self, query: str, *, start_date: str | None = None,
                     source_classes: list[str] | None = None) -> list[SourceItem]: ...

class FinanceProvider(Protocol):
    async def resolve(self, request: SecurityInput) -> InstrumentProfile: ...
    async def market_data(self, instrument: InstrumentProfile) -> MarketData: ...


class NewsProvider(Protocol):
    async def get_news(
        self,
        instrument: InstrumentProfile,
        *,
        start_date: date,
        end_date: date,
    ) -> list[SourceItem]: ...


class SocialProvider(Protocol):
    async def search_social(self, query: str, *, start_date: str | None = None) -> list[SourceItem]: ...



class DemoFinanceProvider:
    async def resolve(self, request: SecurityInput) -> InstrumentProfile:
        from app.schemas import IdentityStatus, AssetType
        return InstrumentProfile(identity_status=IdentityStatus.AMBIGUOUS,
            input_identifier=request.identifier, asset_type=AssetType.UNKNOWN,
            identity_confidence=0,
            ambiguity_notes=["Demo adapter: connect a finance provider to resolve this instrument."])
    async def market_data(self, instrument: InstrumentProfile) -> MarketData:
        return MarketData(instrument_id=instrument.input_identifier,
            warnings=["No live market data provider configured."])

class DemoSearchProvider:
    async def search(self, query: str, *, start_date=None, source_classes=None):
        return []

class DemoSocialProvider:
    async def search_social(self, query: str, *, start_date=None):
        return []



class CombinedFinanceProvider:
    """Finnhub-first finance provider Yahoo Finance fallbackkal."""

    MARKET_FIELDS = (
        "price",
        "market_cap",
        "average_daily_volume",
        "traded_value",
        "pe_ratio",
        "pb_ratio",
        "eps",
        "roe",
        "dividend_yield",
        "aum",
        "ter",
        "tracking_error",
        "bond_yield",
        "coupon",
        "maturity_date",
        "duration",
        "credit_rating",
    )

    def __init__(self, finnhub=None, yahoo=None):
        self.finnhub = finnhub or FinnhubFinanceProvider()
        self.yahoo = yahoo or YahooFinanceProvider()

    async def resolve(
        self,
        request: SecurityInput,
    ) -> InstrumentProfile:
        try:
            primary = await self.finnhub.resolve(request)
        except Exception as exc:
            primary = None
            finnhub_error = str(exc)
        else:
            finnhub_error = None

        # Finnhub hiba vagy NOT_FOUND esetén Yahoo fallback.
        if (
            primary is None
            or primary.identity_status == IdentityStatus.NOT_FOUND
        ):
            try:
                fallback = await self.yahoo.resolve(request)
            except Exception as exc:
                if primary is not None:
                    return primary.model_copy(update={
                        "ambiguity_notes": primary.ambiguity_notes + [
                            f"Yahoo fallback hiba: {exc}"
                        ]
                    })
                raise RuntimeError(
                    f"Finnhub hiba: {finnhub_error}; "
                    f"Yahoo fallback hiba: {exc}"
                ) from exc

            if fallback.identity_status == IdentityStatus.CONFIRMED:
                if finnhub_error:
                    fallback.ambiguity_notes.append(
                        f"Finnhub resolve hiba, Yahoo fallback használva: "
                        f"{finnhub_error}"
                    )
                return fallback

            if primary is not None:
                return primary

            return fallback

        # A Finnhub ambiguity-t nem írjuk felül Yahoo találattal.
        if primary.identity_status == IdentityStatus.AMBIGUOUS:
            return primary

        # Megerősített Finnhub profil kiegészítése Yahoo adatokkal,
        # kizárólag akkor, ha a ticker pontosan megegyezik.
        try:
            secondary = await self.yahoo.resolve(request)
        except Exception:
            return primary

        if (
            secondary.identity_status != IdentityStatus.CONFIRMED
            or not primary.ticker
            or primary.ticker.upper() != (secondary.ticker or "").upper()
        ):
            return primary

        updates = {}

        for field in (
            "canonical_name",
            "isin",
            "issuer",
            "exchange",
            "currency",
            "domicile",
            "sector",
            "industry",
        ):
            if getattr(primary, field) is None:
                value = getattr(secondary, field)
                if value is not None:
                    updates[field] = value

        updates["identifiers"] = {
            **secondary.identifiers,
            **primary.identifiers,
        }
        updates["attributes"] = {
            **secondary.attributes,
            **primary.attributes,
        }

        return primary.model_copy(update=updates)

    async def market_data(
        self,
        instrument: InstrumentProfile,
    ) -> MarketData:
        results = await asyncio.gather(
            self.finnhub.market_data(instrument),
            self.yahoo.market_data(instrument),
            return_exceptions=True,
        )

        finnhub_data, yahoo_data = results

        warnings = []

        if isinstance(finnhub_data, Exception):
            warnings.append(
                f"Finnhub market_data hiba: {finnhub_data}"
            )
            finnhub_data = None

        if isinstance(yahoo_data, Exception):
            warnings.append(
                f"Yahoo market_data hiba: {yahoo_data}"
            )
            yahoo_data = None

        if finnhub_data is None and yahoo_data is None:
            return MarketData(
                instrument_id=instrument.ticker or instrument.input_identifier,
                warnings=warnings or [
                    "Egyik finance provider sem adott piaci adatot."
                ],
            )

        if finnhub_data is not None:
            warnings.extend(finnhub_data.warnings)

        if yahoo_data is not None:
            warnings.extend(yahoo_data.warnings)

        updates = {}

        for field in self.MARKET_FIELDS:
            primary_point = (
                getattr(finnhub_data, field, None)
                if finnhub_data is not None else None
            )
            secondary_point = (
                getattr(yahoo_data, field, None)
                if yahoo_data is not None else None
            )

            # A Finnhub az elsődleges. Ha nincs értéke,
            # a teljes Yahoo DataPoint kerül át.
            if (
                primary_point is not None
                and primary_point.value is not None
            ):
                updates[field] = primary_point
            elif (
                secondary_point is not None
                and secondary_point.value is not None
            ):
                updates[field] = secondary_point
            else:
                updates[field] = None

        updates["warnings"] = list(dict.fromkeys(warnings))

        return MarketData(
            instrument_id=instrument.ticker or instrument.input_identifier,
            **updates,
        )


class PriorityFinanceProvider:
    """
    Általános, prioritásalapú FinanceProvider kompozit.

    A providers listában megadott sorrend határozza meg
    az adatforrások prioritását.
    """

    DATAPOINT_FIELDS = (
        "price",
        "market_cap",
        "average_daily_volume",
        "traded_value",
        "pe_ratio",
        "pb_ratio",
        "eps",
        "roe",
        "dividend_yield",
        "aum",
        "ter",
        "tracking_error",
        "bond_yield",
        "coupon",
        "duration",
    )

    PROFILE_FIELDS = (
        "canonical_name",
        "isin",
        "issuer",
        "exchange",
        "currency",
        "domicile",
        "sector",
        "industry",
    )

    def __init__(self, providers: list[FinanceProvider]):
        if not providers:
            raise ValueError(
                "Legalább egy FinanceProvider megadása kötelező."
            )

        self.providers = list(providers)

    @staticmethod
    def _provider_name(provider):
        return provider.__class__.__name__

    async def resolve(
        self,
        request: SecurityInput,
    ) -> InstrumentProfile:
        errors = []
        primary = None

        for provider in self.providers:
            try:
                result = await provider.resolve(request)
            except Exception as exc:
                errors.append(
                    f"{self._provider_name(provider)} resolve hiba: {exc}"
                )
                continue

            if result.identity_status == IdentityStatus.AMBIGUOUS:
                if primary is None:
                    result.ambiguity_notes.extend(errors)
                    return result

                break

            if result.identity_status == IdentityStatus.NOT_FOUND:
                continue

            if result.identity_status != IdentityStatus.CONFIRMED:
                continue

            if primary is None:
                primary = result
                continue

            # A további profiladatokat csak azonos ticker esetén
            # vesszük át.
            if (
                not primary.ticker
                or not result.ticker
                or primary.ticker.upper() != result.ticker.upper()
            ):
                continue

            updates = {}

            for field in self.PROFILE_FIELDS:
                if getattr(primary, field) is None:
                    value = getattr(result, field)
                    if value is not None:
                        updates[field] = value

            updates["identifiers"] = {
                **result.identifiers,
                **primary.identifiers,
            }

            updates["attributes"] = {
                **result.attributes,
                **primary.attributes,
            }

            primary = primary.model_copy(update=updates)

        if primary is not None:
            primary.ambiguity_notes.extend(errors)
            return primary

        return InstrumentProfile(
            identity_status=IdentityStatus.NOT_FOUND,
            input_identifier=request.identifier,
            asset_type=AssetType.UNKNOWN,
            identity_confidence=0,
            ambiguity_notes=errors or [
                "Egyik FinanceProvider sem talált megfelelő instrumentumot."
            ],
        )

    async def market_data(
        self,
        instrument: InstrumentProfile,
    ) -> MarketData:
        results = await asyncio.gather(
            *[
                provider.market_data(instrument)
                for provider in self.providers
            ],
            return_exceptions=True,
        )

        warnings = []
        successful_results = []

        for provider, result in zip(self.providers, results):
            provider_name = self._provider_name(provider)

            if isinstance(result, Exception):
                warnings.append(
                    f"{provider_name} market_data hiba: {result}"
                )
                continue

            successful_results.append(result)
            warnings.extend(result.warnings)

        # A lista sorrendje megegyezik a provider prioritási
        # sorrendjével.
        updates = {}

        for field in self.DATAPOINT_FIELDS:
            updates[field] = None

            for data in successful_results:
                point = getattr(data, field)

                if point is not None and point.value is not None:
                    updates[field] = point
                    break

        # Egyszerű string mezők kezelése.
        for field in ("maturity_date", "credit_rating"):
            updates[field] = None

            for data in successful_results:
                value = getattr(data, field)

                if value is not None:
                    updates[field] = value
                    break

        # Egyedi metrikák összefésülése.
        # Az első provider értéke élvez prioritást.
        other_metrics = {}

        for data in reversed(successful_results):
            other_metrics.update(data.other_metrics)

        updates["other_metrics"] = other_metrics
        updates["warnings"] = list(dict.fromkeys(warnings))

        return MarketData(
            instrument_id=(
                instrument.ticker
                or instrument.input_identifier
            ),
            **updates,
        )






@dataclass
class NewsFetchResult:
    items: list[SourceItem]
    errors: list[str]


class CombinedNewsProvider:
    """Yahoo és Finnhub hírek egyesítése."""
    """
    def __init__(
        self,
        yahoo: NewsProvider,
        finnhub: NewsProvider,
    ):
        self.yahoo = yahoo
        self.finnhub = finnhub
    """
    def __init__(self, providers: list[NewsProvider]):
        if not providers:
            raise ValueError(
                "Legalább egy NewsProvider megadása kötelező."
            )

        self.providers = list(providers)

    async def get_news(
        self,
        instrument: InstrumentProfile,
        *,
        start_date: date,
        end_date: date,
    ) -> NewsFetchResult:

        """
        providers = [
            ("Yahoo", self.yahoo),
            ("Finnhub", self.finnhub),
        ]
        """

        results = await asyncio.gather(
            *[
                provider.get_news(
                    instrument,
                    start_date=start_date,
                    end_date=end_date,
                )
                for provider in self.providers
            ],
            return_exceptions=True,
        )

        items = []
        errors = []

        for provider, result in zip(self.providers, results):
            
            name = provider.__class__.__name__

            if isinstance(result, Exception):
                errors.append(
                    f"{name} news provider error: {result}"
                )
                continue

            items.extend(result)

        return NewsFetchResult(
            items=items,
            errors=errors,
        )
