from app.schemas import *

def build_markdown(
    i: InstrumentProfile,
    m: MarketData,
    n: NewsAnalysis,
    h: HypothesisSet,
    s: SignalAnalysis,
) -> str:

    out = [
        f"# Financial Intelligence Report: "
        f"{i.canonical_name or i.input_identifier}",

        "> Információs célú kutatás, nem befektetési ajánlás. "
        "A hipotézisek nem igazolt események.",

        "## 1. Instrumentum",

        f"- Azonosítás: {i.identity_status} "
        f"({i.identity_confidence:.0%})",

        f"- Típus: {i.asset_type}",
        f"- Ticker: {i.ticker or 'n/a'}",
        f"- ISIN: {i.isin or 'n/a'}",
        f"- Kibocsátó: {i.issuer or 'n/a'}",
        f"- Tőzsde: {i.exchange or 'n/a'}",
        f"- Deviza: {i.currency or 'n/a'}",
        f"- Szektor: {i.sector or 'n/a'}",
        f"- Iparág: {i.industry or 'n/a'}",
    ]

    # --------------------------------------------------
    # 2. Piaci adatok
    # --------------------------------------------------

    out += [
        "",
        "## 2. Piaci adatok",
        "",
        "| Mutató | Érték | Forrás | Időpont |",
        "|---|---:|---|---|",
    ]

    metric_names = {
        "price": "Ár",
        "market_cap": "Piaci kapitalizáció",
        "average_daily_volume": "Átlagos napi forgalom",
        "traded_value": "Kereskedési érték",
        "pe_ratio": "P/E",
        "pb_ratio": "P/B",
        "eps": "EPS",
        "roe": "ROE",
        "dividend_yield": "Osztalékhozam",
        "aum": "Kezelt vagyon",
        "ter": "TER",
        "tracking_error": "Tracking error",
        "bond_yield": "Kötvényhozam",
        "coupon": "Kupon",
        "duration": "Duration",
    }

    for key, label in metric_names.items():
        dp = getattr(m, key)

        if dp is None:
            continue

        value = (
            f"{dp.value} {dp.unit or ''}".strip()
            if dp.value is not None
            else "n/a"
        )

        out.append(
            f"| {label} | {value} "
            f"| {dp.source_name or 'n/a'} "
            f"| {dp.as_of or 'n/a'} |"
        )

    if m.maturity_date:
        out.append(
            f"| Lejárat | {m.maturity_date} | n/a | n/a |"
        )

    if m.credit_rating:
        out.append(
            f"| Hitelminősítés | {m.credit_rating} "
            "| n/a | n/a |"
        )

    if m.other_metrics:
        for key, dp in m.other_metrics.items():
            value = (
                f"{dp.value} {dp.unit or ''}".strip()
                if dp.value is not None
                else "n/a"
            )

            out.append(
                f"| {key} | {value} "
                f"| {dp.source_name or 'n/a'} "
                f"| {dp.as_of or 'n/a'} |"
            )

    # --------------------------------------------------
    # 3. Hírek és sentiment
    # --------------------------------------------------

    out += [
        "",
        "## 3. Hírek és sentiment",
        "",
        f"- Összesített sentiment: "
        f"{n.overall_sentiment:.1f}/100",

        f"- Hírek sentimentje: "
        f"{n.news_sentiment:.1f}/100",

        f"- Social sentiment: "
        f"{n.social_sentiment if n.social_sentiment is not None else 'n/a'}",

        f"- Analyst sentiment: "
        f"{n.analyst_sentiment if n.analyst_sentiment is not None else 'n/a'}",

        f"- Narratívamomentum: {n.narrative_momentum}",
        f"- Elemzés bizonyossága: {n.confidence:.0%}",
    ]

    if n.themes:
        out += ["", "### Fő narratívák"]

        for theme in n.themes:
            out += [
                "",
                f"#### {theme.theme}",
                theme.summary,
                f"- Irány: {theme.direction}",
                f"- Momentum: {theme.momentum}",
                f"- Bizonyítékok száma: {theme.evidence_count}",
                f"- Bizonyosság: {theme.confidence:.0%}",
            ]

    if n.key_disagreements:
        out += [
            "",
            "### Ellentmondások a hírekben",
        ]

        for disagreement in n.key_disagreements:
            out.append(f"- {disagreement}")

    # --------------------------------------------------
    # 4. Hipotézisek
    # --------------------------------------------------

    out += [
        "",
        "## 4. Kutatási hipotézisek",
        "",
        f"Összes hipotézis: {len(h.hypotheses)}",
    ]

    for hypothesis in h.hypotheses:
        out += [
            "",
            f"### {hypothesis.title}",
            "",
            f"- Irány: {hypothesis.direction}",
            f"- Kategória: {hypothesis.category}",
            f"- Prioritás: {hypothesis.priority}/5",
            f"- Kezdeti bizonyosság: "
            f"{hypothesis.confidence:.0%}",
            f"- Időtáv: {hypothesis.time_horizon}",
            f"- Státusz: {hypothesis.status}",
            "",
            "**Indoklás:**",
            hypothesis.rationale,
            "",
            "**Megerősítő jelek:**",
        ]

        for signal in hypothesis.confirming_signals:
            out.append(f"- {signal}")

        out += [
            "",
            "**Cáfoló jelek:**",
        ]

        for signal in hypothesis.disconfirming_signals:
            out.append(f"- {signal}")

        out += [
            "",
            "**Keresési lekérdezések:**",
        ]

        for query in hypothesis.search_queries:
            out.append(f"- {query}")

    if h.generation_notes:
        out += [
            "",
            "### Hipotézisgenerálási megjegyzések",
        ]

        for note in h.generation_notes:
            out.append(f"- {note}")

    # --------------------------------------------------
    # 5. Jelvadászat és gyakorisági metrikák
    # --------------------------------------------------

    out += [
        "",
        "## 5. Jelvadászat",
        "",
        "| Hipotézis | Említések | Források | Események "
        "| Támogató | Cáfoló |",
        "|---|---:|---:|---:|---:|---:|",
    ]

    for metric in s.frequency:
        out.append(
            f"| {metric.hypothesis_id} "
            f"| {metric.raw_mentions} "
            f"| {metric.unique_sources} "
            f"| {metric.independent_events} "
            f"| {metric.supporting_signals} "
            f"| {metric.contradicting_signals} |"
        )

    if not s.frequency:
        out.append(
            "| Nincs adat | 0 | 0 | 0 | 0 | 0 |"
        )

    # --------------------------------------------------
    # 6. Talált jelek és bizonyítékok
    # --------------------------------------------------

    out += [
        "",
        "## 6. Talált jelek és bizonyítékok",
    ]

    if not s.signals:
        out.append(
            "Nem található értékelhető jel a lefuttatott keresésekben."
        )

    for signal in s.signals:
        out += [
            "",
            f"### {signal.title}",
            "",
            signal.claim_summary,
            "",
            f"- Hipotézis: {signal.hypothesis_id or 'n/a'}",
            f"- Értékelés: {signal.stance}",
            f"- Bizonyítéktípus: {signal.evidence_class}",
            f"- Forrásminőség: {signal.quality}",
            f"- Bizonyosság: {signal.confidence:.0%}",
            f"- Kiadó: {signal.publisher or 'n/a'}",
            f"- Forrástípus: {signal.source_type}",
            f"- Publikálás: {signal.published_at or 'n/a'}",
            f"- Esemény dátuma: {signal.event_date or 'n/a'}",
            f"- Eredeti forrás: {signal.original_source or 'n/a'}",
            f"- Független esemény azonosító: "
            f"{signal.independent_event_id or 'n/a'}",
            f"- Keresési lekérdezés: {signal.query or 'n/a'}",
            f"- URL: {signal.url or 'n/a'}",
        ]

    # --------------------------------------------------
    # 7. Nem talált bizonyítékok
    # --------------------------------------------------

    out += [
        "",
        "## 7. Nem talált bizonyítékok",
    ]

    if s.not_found:
        for item in s.not_found:
            out.append(f"- {item}")
    else:
        out.append(
            "Nincs külön rögzített, találat nélküli hipotézis."
        )

    # --------------------------------------------------
    # 8. Korlátok és módszertan
    # --------------------------------------------------

    out += [
        "",
        "## 8. Korlátok és módszertan",
    ]

    limitations = (
        n.limitations
        + s.coverage_notes
        + m.warnings
    )

    if limitations:
        for item in limitations:
            out.append(f"- {item}")
    else:
        out.append(
            "Az elemzés során nem került külön korlátozás rögzítésre."
        )

    out += [
        "",
        "A keresési említésszám a lefuttatott lekérdezések "
        "és az elérhető források lefedettségét mutatja. "
        "Nem tekinthető az események vagy a piaci előfordulások "
        "önálló statisztikájának.",

        "",
        "A több forrásban megjelenő azonos esemény nem jelent "
        "automatikusan több független bizonyítékot.",

        "",
        "A találat hiánya nem bizonyítja egy esemény hiányát.",

        "",
        "A hipotézisek kutatási kiindulópontok, "
        "nem igazolt tények vagy befektetési ajánlások.",
    ]

    return "\n".join(out)
