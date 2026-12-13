import asyncio
import yfinance as yf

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