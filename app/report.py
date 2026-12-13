from app.schemas import *
def build_markdown(i: InstrumentProfile,m: MarketData,n: NewsAnalysis,h: HypothesisSet,s: SignalAnalysis)->str:
    out=[f"# Financial Intelligence Report: {i.canonical_name or i.input_identifier}",
      "> Információs célú kutatás, nem befektetési ajánlás. A hipotézisek nem igazolt események.",
      "## 1. Instrumentum",f"- Azonosítás: {i.identity_status} ({i.identity_confidence:.0%})",
      f"- Típus: {i.asset_type}; ticker: {i.ticker or 'n/a'}; ISIN: {i.isin or 'n/a'}",
      f"- Kibocsátó: {i.issuer or 'n/a'}; tőzsde: {i.exchange or 'n/a'}; deviza: {i.currency or 'n/a'}",
      "## 2. Piaci adatok","| Mutató | Érték | Forrás / időpont |","|---|---:|---|"]
    for key in ["price","market_cap","average_daily_volume","pe_ratio","pb_ratio","eps","roe","dividend_yield","aum","ter","bond_yield","coupon","duration"]:
        dp=getattr(m,key)
        if dp: out.append(f"| {key} | {dp.value} {dp.unit or ''} | {dp.source_name or 'n/a'} / {dp.as_of or 'n/a'} |")
    out += ["## 3. Hírek és sentiment",f"- Összesített: {n.overall_sentiment:.1f}/100",
      f"- Hírek: {n.news_sentiment:.1f}/100",f"- Social: {n.social_sentiment if n.social_sentiment is not None else 'n/a'}",
      f"- Narratívamomentum: {n.narrative_momentum}"]
    for t in n.themes: out += [f"### {t.theme}",t.summary,f"Irány: {t.direction}; bizonyosság: {t.confidence:.0%}"]
    out += ["## 4. Hipotézisek"]
    for x in h.hypotheses: out += [f"### {x.title} ({x.direction})",x.rationale,
      f"- Kategória: {x.category}; prioritás: {x.priority}; bizonyosság: {x.confidence:.0%}",
      f"- Megerősítő: {'; '.join(x.confirming_signals)}",
      f"- Cáfoló: {'; '.join(x.disconfirming_signals)}",
      f"- Keresések: {'; '.join(x.search_queries)}"]
    out += ["## 5. Jelvadászat","| Hipotézis | Nyers említés | Egyedi forrás | Független esemény |","|---|---:|---:|---:|"]
    for f in s.frequency: out.append(f"| {f.hypothesis_id} | {f.raw_mentions} | {f.unique_sources} | {f.independent_events} |")
    out += ["## 6. Talált jelek"]
    for x in s.signals: out.append(f"- **{x.title}** — {x.claim_summary} ({x.publisher or 'n/a'}, minőség: {x.quality}, {x.url or 'URL nincs'})")
    out += ["## 7. Korlátok és módszertan"]+["- "+x for x in n.limitations+s.coverage_notes+m.warnings]
    out += ["A keresési említésszám csak a lefuttatott lekérdezések és elérhető források lefedettségét mutatja."]
    return "\n\n".join(out)
