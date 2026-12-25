from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal
from pydantic import BaseModel, Field, ConfigDict

class AssetType(StrEnum):
    EQUITY="equity"; ETF="etf"; BOND="bond"; FUND="fund"; COMMODITY_LINKED="commodity_linked"; OTHER="other"; UNKNOWN="unknown"
class IdentityStatus(StrEnum):
    CONFIRMED="confirmed"; PROVISIONAL="provisional"; AMBIGUOUS="ambiguous"; NOT_FOUND="not_found"
class Direction(StrEnum):
    POSITIVE="positive"; NEGATIVE="negative"; NEUTRAL="neutral"
class EvidenceClass(StrEnum):
    OFFICIAL_FACT="official_fact"; REPORTED_CLAIM="reported_claim"; ANALYST_OPINION="analyst_opinion"; COMMENTARY="commentary"; SOCIAL_CLAIM="social_claim"; SPECULATION="speculation"; OTHER="other"
class Tone(StrEnum):
    POSITIVE="positive"; NEGATIVE="negative"; NEUTRAL="neutral"; MIXED="mixed"; UNKNOWN="unknown"
class SourceQuality(StrEnum):
    A="A"; B="B"; C="C"; D="D"; E="E"

class SecurityInput(BaseModel):
    identifier: str = Field(min_length=1)
    lookback_days: int = Field(default=30, ge=1, le=90)
    include_social: bool = True
    max_hypotheses_per_direction: int = Field(default=3, ge=1, le=5)
    language: str = "en"
    output_formats: list[str] = Field(default_factory=lambda: ["markdown","json"])

class DataPoint(BaseModel):
    value: float | str | None = None
    unit: str | None = None
    currency: str | None = None
    as_of: datetime | None = None
    source_name: str | None = None
    source_url: str | None = None
    quality_note: str | None = None

class InstrumentProfile(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    identity_status: IdentityStatus
    input_identifier: str
    canonical_name: str | None = None
    ticker: str | None = None
    isin: str | None = None
    issuer: str | None = None
    exchange: str | None = None
    currency: str | None = None
    asset_type: AssetType = AssetType.UNKNOWN
    domicile: str | None = None
    sector: str | None = None
    industry: str | None = None
    identifiers: dict[str,str] = Field(default_factory=dict)
    identity_confidence: float = Field(default=0, ge=0, le=1)
    ambiguity_notes: list[str] = Field(default_factory=list)
    attributes: dict[str,Any] = Field(default_factory=dict)

class MarketData(BaseModel):
    instrument_id: str
    price: DataPoint | None = None
    market_cap: DataPoint | None = None
    average_daily_volume: DataPoint | None = None
    traded_value: DataPoint | None = None
    pe_ratio: DataPoint | None = None
    pb_ratio: DataPoint | None = None
    eps: DataPoint | None = None
    roe: DataPoint | None = None
    dividend_yield: DataPoint | None = None
    aum: DataPoint | None = None
    ter: DataPoint | None = None
    tracking_error: DataPoint | None = None
    bond_yield: DataPoint | None = None
    coupon: DataPoint | None = None
    maturity_date: str | None = None
    duration: DataPoint | None = None
    credit_rating: str | None = None
    other_metrics: dict[str,DataPoint] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)

class SourceItem(BaseModel):
    id: str
    title: str
    url: str | None = None
    publisher: str | None = None
    source_type: str = "news"
    published_at: datetime | None = None
    event_date: datetime | None = None
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    text: str | None = None
    summary: str | None = None
    evidence_class: EvidenceClass = EvidenceClass.OTHER
    tone: Tone = Tone.UNKNOWN
    relevance: float = Field(default=.5, ge=0, le=1)
    quality: SourceQuality = SourceQuality.E
    canonical_url: str | None = None
    original_source_id: str | None = None
    duplicate_group_id: str | None = None   # Ugyanannak a cikknek a másolatai
    event_group_id: str | None = None       # Ugyanarról a konkrét eseményről szóló különböző cikkek
    metadata: dict[str,Any] = Field(default_factory=dict)


class NewsEventGroup(BaseModel):
    event_id: str = Field(
        description="Unique identifier of the event group."
    )

    article_indices: list[int] = Field(
        default_factory=list,
        description=(
            "Zero-based indices of all articles "
            "belonging to this event."
        ),
    )

    event_title: str = Field(
        description=(
            "Short, factual description of the specific event."
        )
    )

    event_date: str | None = Field(
        default=None,
        description=(
            "Date of the underlying event in ISO format, "
            "if available."
        ),
    )

    explanation: str = Field(
        description=(
            "Brief explanation of why these articles "
            "describe the same event."
        )
    )


class NewsEventDeduplication(BaseModel):
    status: Literal[
        "success",
        "insufficient_information",
        "error",
    ]

    event_groups: list[NewsEventGroup] = Field(
        default_factory=list,
        description=(
            "Groups of articles describing the same "
            "underlying events."
        ),
    )

    message: str = Field(
        default="",
        description=(
            "Explanation of the result or any problem "
            "encountered during event grouping."
        ),
    )


class NarrativeTheme(BaseModel):
    theme: str
    summary: str
    direction: Direction = Direction.NEUTRAL
    momentum: str = "unknown"
    evidence_count: int = 0
    confidence: float = Field(default=.5, ge=0, le=1)

class NewsAnalysis(BaseModel):
    overall_sentiment: float = Field(default=0, ge=-100, le=100)
    news_sentiment: float = Field(default=0, ge=-100, le=100)
    social_sentiment: float | None = Field(default=None, ge=-100, le=100)
    analyst_sentiment: float | None = Field(default=None, ge=-100, le=100)
    narrative_momentum: str = "unknown"
    confidence: float = Field(default=0, ge=0, le=1)
    themes: list[NarrativeTheme] = Field(default_factory=list)
    key_disagreements: list[str] = Field(default_factory=list)
    news_items: list[SourceItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class NewsRelevanceSelection(BaseModel):
    status: Literal[
        "success",
        "missing_input",
        "insufficient_information",
        "error",
    ]

    relevant_indices: list[int] = Field(
        default_factory=list,
        description=(
            "Zero-based indices of all relevant articles. "
            "Must be empty if evaluation was unsuccessful."
        ),
    )

    evaluated_articles: int = Field(
        default=0,
        ge=0,
        description="Number of articles actually evaluated.",
    )

    message: str = Field(
        default="",
        description=(
            "Explanation of the evaluation result or "
            "the problem encountered."
        ),
    )


class Hypothesis(BaseModel):
    id: str
    title: str
    direction: Direction
    category: str
    rationale: str
    confirming_signals: list[str]
    disconfirming_signals: list[str]
    search_queries: list[str]
    source_classes: list[str] = Field(default_factory=list)
    priority: int = Field(default=3, ge=1, le=5)
    confidence: float = Field(default=.5, ge=0, le=1)
    time_horizon: str = "unspecified"
    status: str = "unverified_research_hypothesis"

class HypothesisSet(BaseModel):
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    generation_notes: list[str] = Field(default_factory=list)

class Signal(BaseModel):
    id: str
    hypothesis_id: str | None = None
    title: str
    claim_summary: str
    url: str | None = None
    publisher: str | None = None
    source_type: str
    published_at: datetime | None = None
    event_date: datetime | None = None
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    query: str | None = None
    stance: str = "neutral"
    evidence_class: EvidenceClass = EvidenceClass.OTHER
    quality: SourceQuality = SourceQuality.E
    independent_event_id: str | None = None
    original_source: str | None = None
    confidence: float = Field(default=.5, ge=0, le=1)

class FrequencyMetric(BaseModel):
    hypothesis_id: str
    raw_mentions: int = 0
    unique_sources: int = 0
    independent_events: int = 0
    supporting_signals: int = 0
    contradicting_signals: int = 0
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    daily_counts: dict[str,int] = Field(default_factory=dict)

class SignalAnalysis(BaseModel):
    signals: list[Signal] = Field(default_factory=list)
    frequency: list[FrequencyMetric] = Field(default_factory=list)
    coverage_notes: list[str] = Field(default_factory=list)
    not_found: list[str] = Field(default_factory=list)
