from datetime import datetime, timezone
from app.config import settings


from app.provider_adapters.provider_sdk.finnhub_sdk import (
    FinnhubConfig,
    FinnhubSDK,
)

from app.schemas import (
    SecurityInput,
    InstrumentProfile,
    MarketData,
    DataPoint,
    AssetType,
    IdentityStatus,
)

class FinnhubFinanceProvider:
    """Finnhub-adapter a közös FinanceProvider interfészhez."""

    def __init__(self, sdk=None):
        if sdk is not None:
            self.sdk = sdk
        else:
            if not settings.finnhub_api_key:
                raise ValueError("FINNHUB_API_KEY is not configured")

            self.sdk = FinnhubSDK(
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
