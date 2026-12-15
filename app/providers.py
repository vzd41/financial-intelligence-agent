import asyncio
from datetime import datetime, timezone
from app.config import settings

import yfinance as yf

from app.provider_adapters.finance_adapters.finnhub_sdk_provider import (
    FinnhubConfig,
    FinnhubSDKProvider,
    FinnhubPlanAccessError,
)

from typing import Protocol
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


class YahooFinanceProvider:
    """
        Kiinduló adapter: a termelési változatban a tickerfeloldást szigorúbb ISIN-ellenőrzéssel, 
        több jelölt esetén felhasználói pontosítással, valamint a lekérési hibák 
        és hiányzó mezők részletes kezelésével kell kiegészíteni.
    """

    async def resolve(self, request: SecurityInput):
        return await asyncio.to_thread(
            self._resolve_sync, request
        )

    def _resolve_sync(self, request):
        identifier = request.identifier.strip()

        # Közvetlen ticker-próba
        ticker = yf.Ticker(identifier)

        try:
            info = ticker.get_info() or {}
        except Exception:
            info = {}

        if not info.get("symbol"):
            # Név vagy ISIN alapú keresés
            try:
                search = yf.Search(
                    identifier,
                    max_results=10
                )
                candidates = search.quotes or []
            except Exception:
                candidates = []

            if len(candidates) != 1:
                return InstrumentProfile(
                    identity_status=IdentityStatus.AMBIGUOUS
                    if candidates else IdentityStatus.NOT_FOUND,
                    input_identifier=identifier,
                    asset_type=AssetType.UNKNOWN,
                    identity_confidence=0,
                    ambiguity_notes=[
                        "A Yahoo Finance nem adott egyértelmű "
                        "instrumentumazonosítást."
                    ],
                )

            ticker = yf.Ticker(candidates[0]["symbol"])
            info = ticker.get_info() or {}

        if not info.get("symbol"):
            return InstrumentProfile(
                identity_status=IdentityStatus.NOT_FOUND,
                input_identifier=identifier,
                asset_type=AssetType.UNKNOWN,
                identity_confidence=0,
            )

        quote_type = info.get("quoteType", "").upper()

        asset_types = {
            "EQUITY": AssetType.EQUITY,
            "ETF": AssetType.ETF,
            "MUTUALFUND": AssetType.FUND,
            "BOND": AssetType.BOND,
            "FUTURE": AssetType.COMMODITY_LINKED,
        }

        return InstrumentProfile(
            identity_status=IdentityStatus.CONFIRMED,
            input_identifier=identifier,
            canonical_name=(
                info.get("longName")
                or info.get("shortName")
            ),
            ticker=info.get("symbol"),
            isin=info.get("isin"),
            issuer=info.get("longName"),
            exchange=info.get("fullExchangeName"),
            currency=info.get("currency"),
            asset_type=asset_types.get(
                quote_type, AssetType.OTHER
            ),
            identity_confidence=0.9,
            identifiers={
                "yahoo_symbol": info["symbol"]
            },
        )

    async def market_data(self, instrument):
        return await asyncio.to_thread(
            self._market_data_sync, instrument
        )

    def _market_data_sync(self, instrument):
        ticker = yf.Ticker(instrument.ticker)
        info = ticker.get_info() or {}

        currency = info.get("currency")

        def point(key, unit=None):
            value = info.get(key)
            if value is None:
                return None

            return DataPoint(
                value=value,
                unit=unit,
                currency=currency,
                source_name="Yahoo Finance",
            )

        return MarketData(
            instrument_id=instrument.ticker,

            price=point("currentPrice", currency),
            market_cap=point("marketCap", currency),
            average_daily_volume=point("averageVolume"),

            pe_ratio=point("trailingPE", "ratio"),
            pb_ratio=point("priceToBook", "ratio"),
            eps=point("trailingEps", currency),
            roe=point("returnOnEquity", "ratio"),
            dividend_yield=point(
                "dividendYield", "ratio"
            ),

            aum=point("totalAssets", currency),
            ter=point(
                "annualReportExpenseRatio", "ratio"
            ),

            warnings=[],
        )


class FinnhubFinanceProvider:
    """Finnhub-adapter a közös FinanceProvider interfészhez."""

    def __init__(self, sdk=None):
        if sdk is not None:
            self.sdk = sdk
        else:
            if not settings.finnhub_api_key:
                raise ValueError("FINNHUB_API_KEY is not configured")

            self.sdk = FinnhubSDKProvider(
                config=FinnhubConfig(
                    api_key=settings.finnhub_api_key
                )
            )

    @staticmethod
    def _to_float(value):
        if value is None or isinstance(value, bool):
            return None

        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _as_datetime(timestamp):
        if timestamp is None:
            return None

        try:
            return datetime.fromtimestamp(
                int(timestamp),
                tz=timezone.utc,
            )
        except (TypeError, ValueError, OSError):
            return None

    @staticmethod
    def _asset_type(candidate):
        instrument_type = str(
            candidate.get("type") or ""
        ).lower()

        if "etf" in instrument_type:
            return AssetType.ETF

        if "bond" in instrument_type:
            return AssetType.BOND

        if "fund" in instrument_type:
            return AssetType.FUND

        if "stock" in instrument_type or "equity" in instrument_type:
            return AssetType.EQUITY

        return AssetType.OTHER

    async def resolve(self, request: SecurityInput) -> InstrumentProfile:
        identifier = request.identifier.strip()

        candidates = await self.sdk.search_instrument(identifier)

        if not candidates:
            return InstrumentProfile(
                identity_status=IdentityStatus.NOT_FOUND,
                input_identifier=identifier,
                asset_type=AssetType.UNKNOWN,
                identity_confidence=0,
                ambiguity_notes=[
                    "Finnhub nem talált megfelelő instrumentumot."
                ],
            )

        # Először pontos ticker- vagy megjelenített ticker-egyezést keresünk.
        exact_matches = [
            item for item in candidates
            if identifier.upper() in {
                str(item.get("symbol") or "").upper(),
                str(item.get("displaySymbol") or "").upper(),
            }
        ]

        if len(exact_matches) == 1:
            candidate = exact_matches[0]
        elif len(exact_matches) > 1:
            return InstrumentProfile(
                identity_status=IdentityStatus.AMBIGUOUS,
                input_identifier=identifier,
                asset_type=AssetType.UNKNOWN,
                identity_confidence=0,
                ambiguity_notes=[
                    "A Finnhub több pontos ticker-egyezést adott."
                ],
            )
        elif len(candidates) == 1:
            candidate = candidates[0]
        else:
            return InstrumentProfile(
                identity_status=IdentityStatus.AMBIGUOUS,
                input_identifier=identifier,
                asset_type=AssetType.UNKNOWN,
                identity_confidence=0,
                ambiguity_notes=[
                    "A Finnhub több lehetséges instrumentumot talált."
                ],
                attributes={
                    "finnhub_candidates": candidates
                },
            )

        symbol = candidate.get("symbol")

        if not symbol:
            return InstrumentProfile(
                identity_status=IdentityStatus.NOT_FOUND,
                input_identifier=identifier,
                asset_type=AssetType.UNKNOWN,
                identity_confidence=0,
                ambiguity_notes=[
                    "A Finnhub találat nem tartalmazott tickert."
                ],
            )
        
        """
        profile_unavailable = False

        try:
            profile = await self.sdk.company_profile(symbol=symbol)
            profile = profile or {}
        except FinnhubPlanAccessError:
            profile = {}
            profile_unavailable = True
        """
        profile = await self.sdk.company_profile2(symbol)
        profile = profile or {}


        canonical_name = (
            profile.get("name")
            or candidate.get("description")
        )

        return InstrumentProfile(
            identity_status=IdentityStatus.CONFIRMED,
            input_identifier=identifier,
            canonical_name=canonical_name,
            ticker=profile.get("ticker") or symbol,
            isin=profile.get("isin"),
            issuer=profile.get("name"),
            exchange=(
                profile.get("exchange")
                or candidate.get("mic")
            ),
            currency=profile.get("currency"),
            asset_type=self._asset_type(candidate),
            domicile=profile.get("country"),
            sector=profile.get("finnhubIndustry"),
            identity_confidence=0.9,
            identifiers={
                "finnhub_symbol": symbol,
                "display_symbol": str(
                    candidate.get("displaySymbol") or symbol
                ),
            },
            attributes={
                "finnhub_type": candidate.get("type"),
                "finnhub_country": profile.get("country"),
                "finnhub_weburl": profile.get("weburl"),
                #"company_profile_unavailable": profile_unavailable,
            },
        )

    async def market_data(
        self,
        instrument: InstrumentProfile,
    ) -> MarketData:
        if not instrument.ticker:
            return MarketData(
                instrument_id=instrument.input_identifier,
                warnings=[
                    "A Finnhub piaci adatok lekéréséhez nincs ticker."
                ],
            )

        symbol = instrument.ticker

        warnings = []
        quote = None
        financials = {}

        try:
            quote = await self.sdk.quote(symbol)
        except Exception as exc:
            warnings.append(f"Finnhub quote lekérési hiba: {exc}")

        try:
            result = await self.sdk.basic_financials(symbol)
            financials = (result or {}).get("metric") or {}
        except Exception as exc:
            warnings.append(
                f"Finnhub fundamentális adatok lekérési hiba: {exc}"
            )

        currency = instrument.currency

        def point(
            value,
            unit=None,
            *,
            source="Finnhub",
            as_of=None,
            quality_note=None,
        ):
            numeric_value = self._to_float(value)

            if numeric_value is None:
                return None

            return DataPoint(
                value=numeric_value,
                unit=unit,
                currency=currency,
                as_of=as_of,
                source_name=source,
                quality_note=quality_note,
            )

        quote_as_of = self._as_datetime(
            (quote or {}).get("timestamp")
        )

        current_price = (quote or {}).get("price")

        # A Finnhub marketCapitalization mezője millió USD-ben értendő.
        market_cap = self._to_float(
            financials.get("marketCapitalization")
        )

        if market_cap is not None:
            market_cap *= 1_000_000

        return MarketData(
            instrument_id=symbol,

            price=point(
                current_price,
                currency,
                as_of=quote_as_of,
            ),

            market_cap=point(
                market_cap,
                currency,
                quality_note=(
                    "Finnhub marketCapitalization érték "
                    "millió USD-ről USD-re átszámítva."
                ),
            ),

            average_daily_volume=point(
                financials.get("10DayAverageTradingVolume"),
                "shares",
            ),

            pe_ratio=point(
                financials.get("peTTM"),
                "ratio",
            ),

            pb_ratio=point(
                financials.get("pbAnnual"),
                "ratio",
            ),

            eps=point(
                financials.get("epsTTM"),
                currency,
            ),

            roe=point(
                financials.get("roeTTM"),
                "ratio",
            ),

            dividend_yield=point(
                financials.get("dividendYieldIndicatedAnnual"),
                "percent",
            ),

            warnings=warnings,
        )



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