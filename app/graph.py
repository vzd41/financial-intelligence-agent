from datetime import datetime, timedelta, timezone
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
from app.providers import (
    PriorityFinanceProvider,
    DemoSearchProvider,
    DemoSocialProvider,
)


from app.report import build_markdown

#finance, search, social = DemoFinanceProvider(), DemoSearchProvider(), DemoSocialProvider()
finnhub = FinnhubFinanceProvider()
yahoo = YahooFinanceProvider()
finance, search, social = PriorityFinanceProvider([yahoo, finnhub]), DemoSearchProvider(), DemoSocialProvider()

llm = ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key, temperature=0)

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
    start = (datetime.now(timezone.utc)-timedelta(days=req.lookback_days)).date().isoformat()
    terms = list(dict.fromkeys([p.canonical_name or req.identifier, p.ticker or req.identifier, p.isin or req.identifier]))
    tasks = [search.search(f'"{term}"', start_date=start,
             source_classes=["news","official","analyst","specialist"]) for term in terms]
    if req.include_social:
        tasks += [social.search_social(f'"{term}"', start_date=start) for term in terms]
    batches = await asyncio.gather(*tasks, return_exceptions=True)
    items = []
    errors = list(state.get("errors", []))
    for batch in batches:
        if isinstance(batch, Exception): errors.append(f"provider error: {batch}")
        else: items.extend(batch)
    dedup = {(x.canonical_url or x.url or x.title).lower(): x for x in items}
    items = list(dedup.values())
    if items:
        chain = llm.with_structured_output(NewsAnalysis)
        prompt = "Classify facts, claims, opinions and speculation; synthesize narratives. Do not invent.\n" + "\n".join(
            f"{x.title} | {x.publisher} | {x.url} | {x.summary or x.text or ''}" for x in items)
        analysis = await chain.ainvoke(prompt)
        analysis.news_items = items
    else:
        analysis = NewsAnalysis(limitations=["No search results; configure live provider adapters."])
    return {"source_items":[x.model_dump(mode="json") for x in items],
            "news_analysis":analysis.model_dump(mode="json"),"errors":errors,"current_stage":"news_analyzed"}

async def generate_hypotheses(state: GraphState):
    p = InstrumentProfile.model_validate(state["instrument"])
    n = NewsAnalysis.model_validate(state["news_analysis"])
    req = SecurityInput.model_validate(state["request"])
    chain = llm.with_structured_output(HypothesisSet)
    prompt = (f"Generate up to {req.max_hypotheses_per_direction} positive and negative hypotheses "
        f"for {p.canonical_name or req.identifier}. Asset type: {p.asset_type}. "
        "Include confirming/disconfirming evidence and 2-5 queries per hypothesis. "
        "They are hypotheses, not facts. Context: "+n.model_dump_json())
    hs = await chain.ainvoke(prompt)
    return {"hypothesis_set":hs.model_dump(mode="json"),"current_stage":"hypotheses_generated"}

async def hunt_signals(state: GraphState):
    req = SecurityInput.model_validate(state["request"])
    hs = HypothesisSet.model_validate(state["hypothesis_set"])
    start = (datetime.now(timezone.utc)-timedelta(days=req.lookback_days)).date().isoformat()
    qmap = []
    for h in hs.hypotheses:
        qmap += [(h.id,q) for q in h.search_queries]
        qmap += [(h.id,q) for q in h.disconfirming_signals[:2]]
    qmap = qmap[:40]
    batches = await asyncio.gather(*(search.search(q,start_date=start,
        source_classes=["news","official","analyst","specialist"]) for _,q in qmap), return_exceptions=True)
    signals, grouped = [], {}
    for (hid,q), batch in zip(qmap,batches):
        if isinstance(batch,Exception): continue
        for x in batch:
            signals.append(Signal(id=x.id,hypothesis_id=hid,title=x.title,
                claim_summary=x.summary or x.text or x.title,url=x.url,publisher=x.publisher,
                source_type=x.source_type,published_at=x.published_at,event_date=x.event_date,
                query=q,evidence_class=x.evidence_class,quality=x.quality,
                independent_event_id=x.duplicate_group_id or x.id))
            grouped.setdefault(hid,[]).append(x)
    metrics=[]
    for h in hs.hypotheses:
        rows=grouped.get(h.id,[])
        metrics.append(FrequencyMetric(hypothesis_id=h.id,raw_mentions=len(rows),
            unique_sources=len({x.publisher or x.url or x.id for x in rows}),
            independent_events=len({x.duplicate_group_id or x.id for x in rows})))
    result=SignalAnalysis(signals=signals,frequency=metrics,
        coverage_notes=[f"{len(qmap)} targeted queries attempted."])
    return {"signal_analysis":result.model_dump(mode="json"),"current_stage":"signals_analyzed"}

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
