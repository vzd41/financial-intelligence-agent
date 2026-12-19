from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from typing import TypedDict
import asyncio
from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from app.config import settings
from app.schemas import *


from app.provider_adapters.finance_adapters.finnhub_finance_provider import (
    FinnhubFinanceProvider,
)
from app.provider_adapters.finance_adapters.yahoo_finance_provider import (
    YahooFinanceProvider,
)

from app.provider_adapters.search_adapters.tavily_search_provider import (
    TavilySearchProvider,
)


from app.providers import (
    PriorityFinanceProvider,
    DemoSocialProvider,
)


from app.report import build_markdown

from pathlib import Path
from langchain_core.messages import SystemMessage, HumanMessage


finnhub = FinnhubFinanceProvider()
yahoo = YahooFinanceProvider()

finance = PriorityFinanceProvider([yahoo, finnhub])
search = TavilySearchProvider()
#extract = TavilyExtractProvider()
social = DemoSocialProvider()

llm = ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key, temperature=0)


BASE_DIR = Path(__file__).resolve().parent.parent
PROMPTS_DIR = BASE_DIR / "prompts"


def load_prompt(
    prompt_name: str,
    **variables,
) -> str:
    """
    Prompt betöltése a prompts könyvtárból,
    majd a változók behelyettesítése.
    """
    prompt_path = PROMPTS_DIR / prompt_name

    if not prompt_path.is_file():
        raise FileNotFoundError(
            f"Prompt file not found: {prompt_path}"
        )

    template = prompt_path.read_text(encoding="utf-8")

    try:
        return template.format(**variables)
    except KeyError as exc:
        raise ValueError(
            f"Missing prompt variable {exc} in {prompt_name}"
        ) from exc



# ----- Keresési Segédfüggvények -----


def _unique_queries(queries: list[str]) -> list[str]:
    """Üres és duplikált keresőkifejezések eltávolítása."""
    result = []
    seen = set()

    for query in queries:
        query = " ".join(query.split())
        key = query.casefold()

        if query and key not in seen:
            seen.add(key)
            result.append(query)

    return result


def _build_news_search_tiers(
    p: InstrumentProfile,
    req: SecurityInput,
) -> list[tuple[int, list[str]]]:
    """
    Lépcsőzetes keresési stratégia:
    szűk instrumentumkereséstől a tágabb vállalati és szektorhírekig.
    """

    name = p.canonical_name or req.identifier
    ticker = p.ticker
    isin = p.isin
    issuer = p.issuer

    sector = p.sector
    industry = p.industry

    asset_type = str(p.asset_type)

    asset_keywords = {
        "equity": "stock shares equity",
        "etf": "ETF fund",
        "fund": "investment fund",
        "bond": "bond fixed income debt",
        "commodity_linked": "commodity investment",
    }.get(asset_type, "financial instrument investment")

    # 1. kör: közvetlen instrumentumazonosítók.
    identity_queries = []

    if ticker:
        identity_queries.append(
            f'"{ticker}" {asset_keywords} financial news'
        )

    if name:
        identity_queries.append(
            f'"{name}" {asset_keywords} news'
        )

    if isin:
        identity_queries.append(
            f'"{isin}" financial news market'
        )

    # 2. kör: vállalati és pénzügyi események.
    company_queries = [
        f'"{name}" earnings financial results',
        f'"{name}" business updates financial outlook',
        f'"{name}" investment guidance revenue growth',
    ]

    if issuer and issuer.casefold() != name.casefold():
        company_queries.extend([
            f'"{issuer}" financial news',
            f'"{issuer}" earnings results business updates',
        ])

    if ticker:
        company_queries.append(
            f'"{ticker}" market performance financial developments'
        )

    # 3. kör: vállalati hírek szektor- és iparági kontextussal.
    sector_queries = []

    if sector:
        sector_queries.extend([
            f'"{name}" "{sector}" industry news',
            f'"{name}" "{sector}" market trends developments',
            f'"{name}" "{sector}" regulation competition investment',
        ])

    if industry:
        sector_queries.extend([
            f'"{name}" "{industry}" industry developments',
            f'"{name}" "{industry}" demand competition outlook',
        ])

    # 4. kör: tágabb, hosszabb távú vállalati és piaci keresés.
    broad_queries = [
        f'"{name}" investor relations press release',
        f'"{name}" strategic developments expansion acquisition',
        f'"{name}" regulatory developments legal proceedings',
        f'"{name}" market outlook industry trends',
    ]

    if sector:
        broad_queries.extend([
            f'"{name}" "{sector}" investment market outlook',
            f'"{sector}" industry developments financial markets',
        ])

    if industry:
        broad_queries.append(
            f'"{industry}" industry outlook financial news'
        )

    return [
        (req.lookback_days, _unique_queries(identity_queries)),
        (max(req.lookback_days, 30), _unique_queries(company_queries)),
        (max(req.lookback_days, 90), _unique_queries(sector_queries)),
        (365, _unique_queries(broad_queries)),
    ]



def _source_dedup_key(item: SourceItem) -> str:
    """Stabil kulcs ugyanazon cikk különböző URL-változatainak felismerésére."""
    raw_url = item.canonical_url or item.url

    if raw_url:
        parts = urlsplit(raw_url.strip())

        # Követő és kampányparaméterek eltávolítása.
        ignored_params = {
            "fbclid",
            "gclid",
            "mc_cid",
            "mc_eid",
        }

        query = [
            (key, value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if not key.lower().startswith("utm_")
            and key.lower() not in ignored_params
        ]

        normalized_url = urlunsplit((
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path.rstrip("/"),
            urlencode(query, doseq=True),
            "",
        ))

        return normalized_url.lower()

    normalized_title = " ".join(item.title.casefold().split())
    return f"title:{normalized_title}"


def _merge_source_items(
    existing: SourceItem,
    incoming: SourceItem,
) -> SourceItem:
    """Két azonos cikk adatainak összeolvasztása információvesztés nélkül."""

    def prefer_existing(first, second):
        return first if first not in (None, "") else second

    # A hosszabb szöveg általában teljesebb tartalmat jelent.
    text = max(
        (existing.text, incoming.text),
        key=lambda value: len(value or ""),
    )

    summary = max(
        (existing.summary, incoming.summary),
        key=lambda value: len(value or ""),
    )

    quality_rank = {
        "A": 1,
        "B": 2,
        "C": 3,
        "D": 4,
        "E": 5,
    }

    quality = min(
        (existing.quality, incoming.quality),
        key=lambda value: quality_rank.get(value.value, 99),
    )

    evidence_class = (
        existing.evidence_class
        if existing.evidence_class != EvidenceClass.OTHER
        else incoming.evidence_class
    )

    tone = (
        existing.tone
        if existing.tone != Tone.UNKNOWN
        else incoming.tone
    )

    return existing.model_copy(update={
        "title": prefer_existing(existing.title, incoming.title),
        "url": prefer_existing(existing.url, incoming.url),
        "canonical_url": prefer_existing(
            existing.canonical_url,
            incoming.canonical_url,
        ),
        "publisher": prefer_existing(
            existing.publisher,
            incoming.publisher,
        ),
        "source_type": prefer_existing(
            existing.source_type,
            incoming.source_type,
        ),
        "published_at": prefer_existing(
            existing.published_at,
            incoming.published_at,
        ),
        "event_date": prefer_existing(
            existing.event_date,
            incoming.event_date,
        ),
        "text": text,
        "summary": summary,
        "evidence_class": evidence_class,
        "tone": tone,
        "relevance": max(existing.relevance, incoming.relevance),
        "quality": quality,
        "original_source_id": prefer_existing(
            existing.original_source_id,
            incoming.original_source_id,
        ),
        "duplicate_group_id": prefer_existing(
            existing.duplicate_group_id,
            incoming.duplicate_group_id,
        ),
        "metadata": {
            **incoming.metadata,
            **existing.metadata,
        },
    })


def _deduplicate_source_items(
    items: list[SourceItem],
) -> list[SourceItem]:
    """Azonos cikkek összevonása, az összes elérhető tartalom megőrzésével."""
    deduplicated = {}

    for item in items:
        key = _source_dedup_key(item)

        if key in deduplicated:
            deduplicated[key] = _merge_source_items(
                deduplicated[key],
                item,
            )
        else:
            deduplicated[key] = item

    return list(deduplicated.values())




class GraphState(TypedDict, total=False):
    request: dict
    instrument: dict
    market_data: dict
    source_items: list[dict]
    news_analysis: dict
    hypothesis_set: dict
    signal_analysis: dict
    markdown_report: str
    errors: list[str]
    current_stage: str


async def resolve_instrument(state: GraphState):
    req = SecurityInput.model_validate(state["request"])
    profile = await finance.resolve(req)
    market = await finance.market_data(profile)
    return {"instrument": profile.model_dump(mode="json"),
            "market_data": market.model_dump(mode="json"), "current_stage":"instrument_resolved"}


def after_resolution(state: GraphState):
    p = InstrumentProfile.model_validate(state["instrument"])
    return "stop" if p.identity_status in ("ambiguous","not_found") else "continue"


async def collect_news(state: GraphState):
    req = SecurityInput.model_validate(state["request"])
    p = InstrumentProfile.model_validate(state["instrument"])

    errors = list(state.get("errors", []))

    search_tiers = _build_news_search_tiers(p, req)

    items = []

    # Tavily keresés: csak találat nélküli kör esetén bővítünk.
    for days, queries in search_tiers:
        if not queries:
            continue

        start = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()

        batches = await asyncio.gather(
            *[
                search.search(
                    query,
                    start_date=start,
                )
                for query in queries
            ],
            return_exceptions=True,
        )

        tier_items = []

        for query, batch in zip(queries, batches):
            if isinstance(batch, Exception):
                errors.append(
                    f"Tavily search error ({query}): {batch}"
                )
            else:
                tier_items.extend(batch)

        tier_items = _deduplicate_source_items(tier_items)

        print(
            f"News search: {days} days, "
            f"{len(queries)} queries, "
            f"{len(tier_items)} results"
        )

        if tier_items:
            items = tier_items
            break


    items = _deduplicate_source_items(items)

    if items:
        chain = llm.with_structured_output(NewsAnalysis)

        articles = []

        for index, item in enumerate(items, start=1):
            articles.append(
                f"""
                    ARTICLE {index}
                    Title: {item.title}
                    Publisher: {item.publisher or "Unknown"}
                    URL: {item.url or item.canonical_url or "Unavailable"}
                    Published at: {item.published_at or "Unknown"}

                    SUMMARY:
                    {item.summary or "Not available"}

                    FULL ARTICLE TEXT:
                    {item.text or "Not available"}
                """
            )


        prompt = load_prompt(
            "news_analysis.md",
            instrument_name=p.canonical_name or req.identifier,
            ticker_or_isin=p.ticker or p.isin or req.identifier,
            start_date=start,
            end_date=datetime.now(timezone.utc).date().isoformat(),
            articles="\n".join(articles),
        )

        system_prompt = load_prompt("system.md")

        analysis = await chain.ainvoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=prompt),
        ])

        analysis.news_items = items

    else:
        analysis = NewsAnalysis(
            limitations=[
                "No search results; configure live provider adapters."
            ]
        )

    

    return {"source_items":[x.model_dump(mode="json") for x in items],
            "news_analysis":analysis.model_dump(mode="json"),"errors":errors,"current_stage":"news_analyzed"}



async def generate_hypotheses(state: GraphState):
    p = InstrumentProfile.model_validate(state["instrument"])
    m = MarketData.model_validate(state["market_data"])
    n = NewsAnalysis.model_validate(state["news_analysis"])
    req = SecurityInput.model_validate(state["request"])

    # Feladatspecifikus prompt betöltése.
    prompt = load_prompt(
        "hypothesis_generation.md",
        max_per_direction=req.max_hypotheses_per_direction,
        instrument_name=p.canonical_name or req.identifier,
        identifier=p.ticker or p.isin or req.identifier,
        instrument_profile=p.model_dump_json(indent=2),
        market_data=m.model_dump_json(indent=2),
        news_analysis=n.model_dump_json(indent=2),
    )

    # Közös rendszerutasítás betöltése.
    system_prompt = load_prompt("system.md")

    # Strukturált LLM-válasz.
    chain = llm.with_structured_output(HypothesisSet)

    hs = await chain.ainvoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=prompt),
    ])

    return {
        "hypothesis_set": hs.model_dump(mode="json"),
        "current_stage": "hypotheses_generated",
    }



async def hunt_signals(state: GraphState):
    req = SecurityInput.model_validate(state["request"])
    hs = HypothesisSet.model_validate(state["hypothesis_set"])

    start = (
        datetime.now(timezone.utc)
        - timedelta(days=req.lookback_days)
    ).date().isoformat()

    qmap = []

    for hypothesis in hs.hypotheses:
        qmap += [
            (hypothesis.id, query)
            for query in hypothesis.search_queries
        ]

        qmap += [
            (hypothesis.id, query)
            for query in hypothesis.disconfirming_signals[:2]
        ]

    qmap = qmap[:40]

    batches = await asyncio.gather(
        *[
            search.search(
                query,
                start_date=start,
            )
            for _, query in qmap
        ],
        return_exceptions=True,
    )

    # Hipotézisenként tároljuk az egyedi cikkeket.
    # Ugyanaz a cikk több keresési lekérdezésből is érkezhet.
    grouped = {}

    for (hypothesis_id, query), batch in zip(qmap, batches):
        if isinstance(batch, Exception):
            continue

        hypothesis_items = grouped.setdefault(
            hypothesis_id,
            {},
        )

        for item in batch:
            key = _source_dedup_key(item)

            if key in hypothesis_items:
                existing_item, original_query = hypothesis_items[key]

                hypothesis_items[key] = (
                    _merge_source_items(existing_item, item),
                    original_query,
                )
            else:
                hypothesis_items[key] = (item, query)

    signals = []
    metrics = []

    for hypothesis in hs.hypotheses:
        entries = grouped.get(hypothesis.id, {})

        rows = [
            (item, query)
            for item, query in entries.values()
        ]

        for item, query in rows:
            independent_event_id = (
                item.duplicate_group_id
                or _source_dedup_key(item)
            )

            signals.append(
                Signal(
                    id=item.id,
                    hypothesis_id=hypothesis.id,
                    title=item.title,
                    claim_summary=(
                        item.summary
                        or item.text
                        or item.title
                    ),
                    url=item.url or item.canonical_url,
                    publisher=item.publisher,
                    source_type=item.source_type,
                    published_at=item.published_at,
                    event_date=item.event_date,
                    query=query,
                    evidence_class=item.evidence_class,
                    quality=item.quality,
                    independent_event_id=independent_event_id,
                )
            )

        # A forrásokat publisher szerint számoljuk.
        unique_sources = {
            (
                item.publisher.casefold().strip()
                if item.publisher
                else (
                    urlsplit(item.url or item.canonical_url).netloc.lower()
                    or item.id
                )
            )
            for item, _ in rows
        }

        # Azonos duplicate_group_id azonos eseményt jelent.
        independent_events = {
            item.duplicate_group_id or _source_dedup_key(item)
            for item, _ in rows
        }

        metrics.append(
            FrequencyMetric(
                hypothesis_id=hypothesis.id,
                raw_mentions=len(rows),
                unique_sources=len(unique_sources),
                independent_events=len(independent_events),
            )
        )

    result = SignalAnalysis(
        signals=signals,
        frequency=metrics,
        coverage_notes=[
            f"{len(qmap)} targeted queries attempted.",
            "Duplicate search results were merged per hypothesis.",
        ],
    )

    return {
        "signal_analysis": result.model_dump(mode="json"),
        "current_stage": "signals_analyzed",
    }


async def make_report(state: GraphState):
    p=InstrumentProfile.model_validate(state["instrument"])
    m=MarketData.model_validate(state["market_data"])
    n=NewsAnalysis.model_validate(state["news_analysis"])
    h=HypothesisSet.model_validate(state["hypothesis_set"])
    s=SignalAnalysis.model_validate(state["signal_analysis"])
    return {"markdown_report":build_markdown(p,m,n,h,s),"current_stage":"completed"}


def build_graph(checkpointer=None):
    g=StateGraph(GraphState)
    for name,node in [("resolve",resolve_instrument),("news",collect_news),
        ("hypotheses",generate_hypotheses),("signals",hunt_signals),("report",make_report)]:
        g.add_node(name,node)
    g.set_entry_point("resolve")
    g.add_conditional_edges("resolve",after_resolution,{"stop":END,"continue":"news"})
    g.add_edge("news","hypotheses"); g.add_edge("hypotheses","signals")
    g.add_edge("signals","report"); g.add_edge("report",END)
    return g.compile(checkpointer=checkpointer)
