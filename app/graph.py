from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from typing import TypedDict, Literal
from collections import Counter
import unicodedata

import asyncio
from langgraph.graph import StateGraph, END

from langchain_openai import ChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI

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

from app.provider_adapters.news_adapters.finnhub_news_provider import (
    FinnhubNewsProvider,
)

from app.provider_adapters.news_adapters.yahoo_news_provider import (
    YahooNewsProvider,
)


from app.providers import (
    PriorityFinanceProvider,
    CombinedNewsProvider,
    DemoSocialProvider,
)


from app.report import build_markdown

from pathlib import Path
from langchain_core.messages import SystemMessage, HumanMessage

from pydantic import BaseModel, Field



finnhub_finance = FinnhubFinanceProvider()
yahoo_finance = YahooFinanceProvider()

finance = PriorityFinanceProvider([yahoo_finance, finnhub_finance])


search = TavilySearchProvider()
#extract = TavilyExtractProvider()

finnhub_news = FinnhubNewsProvider()
yahoo_news = YahooNewsProvider(max_results=100)

news_provider = CombinedNewsProvider([yahoo_news, finnhub_news])


social = DemoSocialProvider()

#llm = ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key, temperature=0)
print("\n\n========GOOGLE MODEL========\n", settings.google_model, '\n============================\n')
llm = ChatGoogleGenerativeAI(model=settings.google_model, api_key=settings.google_api_key, temperature=0)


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



EXCLUDED_DOMAINS = [
    "tavily.com",
    "tradingview.com",
    "finviz.com",
    "macrotrends.net",
]

EXCLUDED_URL_PATTERNS = [
    "/quote/",
    "/quotes/",
    "/symbol/",
    "/symbols/",
    "/chart/",
    "/charts/",
    "/stock/",
    "/stocks/",
]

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
            #f'"{ticker}" {asset_keywords} financial news'
            f'"{ticker}" "{name}" company financial news'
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
        (max(req.lookback_days, 90), _unique_queries(company_queries)),
        (max(req.lookback_days, 180), _unique_queries(sector_queries)),
        (365, _unique_queries(broad_queries)),
    ]


def _source_dedup_key(item: SourceItem) -> str:
    """
    Stabil kulcs ugyanazon cikk különböző URL-változatainak
    felismerésére.

    URL hiányában a cím és a kiadó együtt határozza meg
    a cikk azonosságát.
    """
    raw_url = item.canonical_url or item.url

    if raw_url:
        parts = urlsplit(raw_url.strip())

        ignored_params = {
            "fbclid",
            "gclid",
            "mc_cid",
            "mc_eid",
        }

        query = sorted(
            (
                key,
                value,
            )
            for key, value in parse_qsl(
                parts.query,
                keep_blank_values=True,
            )
            if not key.lower().startswith("utm_")
            and key.lower() not in ignored_params
        )

        hostname = (parts.hostname or "").lower()

        # A www előtag nem jelent külön cikket.
        if hostname.startswith("www."):
            hostname = hostname[4:]

        normalized_url = urlunsplit((
            parts.scheme.lower(),
            hostname,
            parts.path.rstrip("/"),
            urlencode(query, doseq=True),
            "",
        ))

        return normalized_url.lower()

    # URL nélküli cikkeknél cím + kiadó.
    normalized_title = " ".join(
        item.title.casefold().split()
    )

    normalized_publisher = " ".join(
        (item.publisher or "unknown").casefold().split()
    )

    return (
        f"title:{normalized_title}"
        f"|publisher:{normalized_publisher}"
    )


CROSS_PROVIDER_DEDUP_TIME_TOLERANCE = timedelta(minutes=5)


def _normalize_news_title(title: str) -> str:
    """
    Kis- és nagybetűtől, valamint írásjelektől
    független cím-összehasonlítást tesz lehetővé.
    """
    normalized = unicodedata.normalize(
        "NFKC",
        title,
    ).casefold()

    normalized = "".join(
        char if char.isalnum() else " "
        for char in normalized
    )

    return " ".join(normalized.split())


def _cross_provider_dedup_fields(
    item: SourceItem,
) -> tuple[str, str, datetime] | None:
    """
    Keresztprovider-deduplikációhoz szükséges adatok.

    Csak Yahoo és Finnhub cikkekre alkalmazható.
    """
    provider = (
        item.metadata.get("provider") or ""
    ).casefold()

    if provider not in {"yahoo", "finnhub"}:
        return None

    title = _normalize_news_title(item.title)

    if not title or item.published_at is None:
        return None

    published_at = item.published_at

    if published_at.tzinfo is None:
        published_at = published_at.replace(
            tzinfo=timezone.utc
        )
    else:
        published_at = published_at.astimezone(
            timezone.utc
        )

    return provider, title, published_at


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

    metadata = {
        **incoming.metadata,
        **existing.metadata,
    }

    providers = set()

    for source_metadata in (
        existing.metadata,
        incoming.metadata,
    ):
        provider = source_metadata.get("provider")

        if provider:
            providers.add(provider)

        providers.update(
            source_metadata.get("providers", [])
        )

    if providers:
        metadata["providers"] = sorted(providers)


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
        "metadata": metadata,
    })


def _deduplicate_source_items_old(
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


def _deduplicate_source_items(
    items: list[SourceItem],
) -> list[SourceItem]:
    """
    Az azonos hírcikkek felismerése és összevonása.

    A deduplikáció két egymást követő módszert használ:

    1. Elsődleges deduplikáció:
       Azonos URL vagy azonos cím + kiadó alapján
       felismeri az ismétlődő cikkeket.

    2. Keresztprovider-deduplikáció:
       Ha a Yahoo és a Finnhub ugyanazt a cikket
       eltérő URL-en adja vissza, akkor a normalizált
       cím és a publikálási idő alapján is összevetjük őket.

    Keresztprovider-egyezés feltételei:
       - az egyik cikk Yahoo, a másik Finnhub forrásból származik;
       - a normalizált címük pontosan megegyezik;
       - publikálási idejük közötti eltérés legfeljebb 5 perc.

    Az összevonás során a _merge_source_items()
    gondoskodik az elérhető információk megőrzéséről.
    """

    # Ebben a listában tároljuk a már feldolgozott,
    # egyedi cikkeket.
    #
    # Ha egy új cikkről kiderül, hogy egy már meglévő
    # cikk másik forrásból származó példánya, akkor
    # nem új elemet hozunk létre, hanem a meglévőt frissítjük.
    deduplicated: list[SourceItem] = []

    # Az elsődleges deduplikációhoz tartozó index.
    #
    # A kulcsot a _source_dedup_key() állítja elő:
    # - URL esetén normalizált URL-t használ;
    # - URL hiányában normalizált cím + kiadó kombinációt.
    #
    # Az érték annak a cikknek az indexe, amelyet
    # a deduplicated listában már eltároltunk.
    source_key_positions: dict[str, int] = {}

    # A keresztprovider-deduplikációhoz tartozó index.
    #
    # A normalizált címhez eltároljuk az összes olyan
    # cikk indexét, amelynél rendelkezésre áll:
    # - Yahoo vagy Finnhub provider-azonosító;
    # - érvényes publikálási dátum;
    # - normalizálható cím.
    #
    # Egy címhez több cikk is tartozhat, ezért set-et
    # használunk egyetlen index helyett.
    title_positions: dict[str, set[int]] = {}

    def register_cross_provider_candidate(index: int):
        """
        Egy már eltárolt cikket felvesz a keresztprovider-
        deduplikációhoz használt címindexbe.

        Erre akkor is szükség lehet, ha egy korábbi
        URL-alapú összevonás során a cikk új információt,
        például publikálási dátumot kapott.
        """

        # Lekérjük a cikk providerét, normalizált címét
        # és publikálási dátumát.
        fields = _cross_provider_dedup_fields(
            deduplicated[index]
        )

        # Ha a cikk nem Yahoo/Finnhub forrásból származik,
        # vagy hiányzik a címe vagy publikálási dátuma,
        # akkor nem használható keresztprovider-egyezéshez.
        if fields is None:
            return

        _, title, _ = fields

        # A címhez hozzárendeljük a cikk listabeli indexét.
        #
        # A set megakadályozza, hogy ugyanaz az index
        # többször szerepeljen a címhez tartozó listában.
        title_positions.setdefault(
            title,
            set(),
        ).add(index)

    # Minden beérkező cikket egyenként feldolgozunk.
    for item in items:

        # --------------------------------------------------
        # 1. Elsődleges, URL-alapú deduplikáció
        # --------------------------------------------------

        # Meghatározzuk a cikk elsődleges azonossági kulcsát.
        # Ez elsősorban az URL normalizált változata.
        # URL hiányában a cím + kiadó kombinációját használja.
        url_key = _source_dedup_key(item)

        # Ellenőrizzük, hogy találkoztunk-e már ugyanezzel
        # az elsődleges azonosítóval.
        if url_key in source_key_positions:

            # Megkeressük a már eltárolt cikk helyét.
            position = source_key_positions[url_key]

            # Ahelyett, hogy megtartanánk mindkét példányt,
            # összeolvasztjuk az adataikat.
            #
            # Így megmaradhat például:
            # - a hosszabb összefoglaló;
            # - a teljesebb cikktext;
            # - a hiányzó publikálási dátum;
            # - a már rendelkezésre álló metadata.
            deduplicated[position] = _merge_source_items(
                deduplicated[position],
                item,
            )

            # Az összeolvasztás után újra regisztráljuk a cikket.
            #
            # Például előfordulhat, hogy az első példánynál
            # nem volt publikálási dátum, a most érkezőnél
            # viszont már rendelkezésre áll.
            #
            # Így a cikk a következő lépésekben már
            # keresztprovider-egyezésre is alkalmas lehet.
            register_cross_provider_candidate(position)

            # A cikket már kezeltük, ezért nem kell
            # tovább vizsgálni.
            continue

        # --------------------------------------------------
        # 2. Keresztprovider-deduplikáció előkészítése
        # --------------------------------------------------

        # Lekérjük az új cikk providerét, normalizált címét
        # és publikálási idejét.
        incoming_fields = _cross_provider_dedup_fields(item)

        # Ebben tároljuk annak a már meglévő cikknek
        # az indexét, amellyel az új cikk egyezést mutat.
        #
        # Alapértelmezésben nincs egyezés.
        duplicate_position = None

        # Ha az új cikk nem Yahoo/Finnhub forrásból származik,
        # vagy nincs publikálási dátuma, akkor a keresztprovider-
        # deduplikációt nem tudjuk elvégezni.
        #
        # Ilyenkor a cikk az elsődleges kulcs alapján
        # még önálló cikként bekerülhet a listába.
        if incoming_fields is not None:

            incoming_provider, incoming_title, incoming_date = (
                incoming_fields
            )

            # Csak azokat a korábban eltárolt cikkeket vizsgáljuk,
            # amelyek normalizált címe megegyezik az új cikkével.
            #
            # Nem kell az összes eddigi cikket végigjárnunk.
            #
            # A rendezés determinisztikus sorrendet biztosít:
            # több lehetséges egyezés esetén mindig ugyanazt
            # az első megfelelő cikket választjuk ki.
            for position in sorted(
                title_positions.get(incoming_title, set())
            ):

                # Lekérjük a korábbi cikk összehasonlításhoz
                # szükséges adatait.
                existing = deduplicated[position]

                existing_fields = _cross_provider_dedup_fields(
                    existing
                )

                # Ha a korábbi cikk időpontja vagy providere
                # időközben nem áll rendelkezésre,
                # nem használható összehasonlításra.
                if existing_fields is None:
                    continue

                existing_provider, _, existing_date = (
                    existing_fields
                )

                # Csak különböző providerből származó
                # cikkeket akarunk itt összevonni.
                #
                # Két Yahoo-cikket vagy két Finnhub-cikket
                # nem vonunk össze pusztán azonos cím alapján.
                if existing_provider == incoming_provider:
                    continue

                # Kifejezetten a Yahoo–Finnhub párost keressük.
                #
                # Ez megakadályozza, hogy a jövőben más,
                # hasonló metadata-struktúrájú provider
                # véletlenül bekerüljön ebbe a szabályba.
                if {
                    existing_provider,
                    incoming_provider,
                } != {"yahoo", "finnhub"}:
                    continue

                # A cím már megegyezik.
                # Most a publikálási időpontokat hasonlítjuk össze.
                #
                # Az 5 perces tolerancia kezeli az esetleges
                # kisebb időbélyeg-eltéréseket, miközben
                # csökkenti annak kockázatát, hogy egy
                # azonos című, de más időpontban megjelent
                # cikket tévesen összevonjunk.
                if (
                    abs(incoming_date - existing_date)
                    <= CROSS_PROVIDER_DEDUP_TIME_TOLERANCE
                ):

                    # Megtaláltuk az egyező cikket.
                    # Eltároljuk a már létező cikk indexét.
                    duplicate_position = position

                    # Nem keresünk tovább:
                    # az első megfelelő egyezés elegendő.
                    break

        # --------------------------------------------------
        # 3. Egyező Yahoo–Finnhub cikk összevonása
        # --------------------------------------------------

        if duplicate_position is not None:

            # A két különböző URL-en érkező cikket
            # egyetlen SourceItem objektummá olvasztjuk.
            deduplicated[duplicate_position] = (
                _merge_source_items(
                    deduplicated[duplicate_position],
                    item,
                )
            )

            # Az új cikk elsődleges kulcsát is hozzárendeljük
            # a már meglévő cikk indexéhez.
            #
            # Így ha ugyanez a Finnhub- vagy Yahoo-URL
            # később ismét megérkezik, az elsődleges
            # deduplikáció már közvetlenül felismeri.
            source_key_positions[url_key] = duplicate_position

            # Az összevont cikket frissítjük a címindexben is.
            #
            # Ez különösen akkor fontos, ha később ugyanahhoz
            # a cikkhez további provider-példány érkezik.
            register_cross_provider_candidate(
                duplicate_position
            )

            # Az új cikk már beolvadt a meglévőbe.
            # Nem szabad új elemként hozzáadni.
            continue

        # --------------------------------------------------
        # 4. Nem találtunk egyezést: új egyedi cikk
        # --------------------------------------------------

        # Ha egyik deduplikációs módszer sem talált egyezést,
        # a cikket új elemként hozzáadjuk az eredménylistához.
        position = len(deduplicated)

        deduplicated.append(item)

        # Elmentjük az elsődleges kulcsát és a listabeli helyét.
        # A később érkező azonos URL-es példányokat így
        # közvetlenül meg tudjuk találni.
        source_key_positions[url_key] = position

        # Ha a cikk alkalmas keresztprovider-összehasonlításra,
        # a normalizált címe alapján is indexeljük.
        register_cross_provider_candidate(position)

    # A végén minden cikkből csak az összevont,
    # egyedi példányokat tartalmazó lista marad.
    return deduplicated


def _filter_news_by_published_date(
    items: list[SourceItem],
    *,
    start_date: date,
    end_date: date,
) -> tuple[list[SourceItem], int, int]:
    """
    Kiszűri az ismeretlen dátumú és a dátumablakon
    kívül publikált cikkeket.

    Visszatérés:
        - megtartott cikkek
        - dátum nélküli cikkek száma
        - dátumablakon kívüli cikkek száma
    """
    filtered_items = []
    missing_date_count = 0
    outside_date_range_count = 0

    for item in items:
        if item.published_at is None:
            missing_date_count += 1
            continue

        published_at = item.published_at

        # A timezone nélküli dátumot UTC-ként kezeljük.
        if published_at.tzinfo is None:
            published_at = published_at.replace(
                tzinfo=timezone.utc
            )
        else:
            published_at = published_at.astimezone(
                timezone.utc
            )

        published_date = published_at.date()

        if not start_date <= published_date <= end_date:
            outside_date_range_count += 1
            continue

        filtered_items.append(item)

    return (
        filtered_items,
        missing_date_count,
        outside_date_range_count,
    )


def _compact_article(
    item: SourceItem,
    index: int,
    *,
    summary_limit: int = 1200,
) -> str:
    """
    Rövid reprezentáció LLM-hívásokhoz.
    A teljes SourceItem.text változatlanul megmarad.
    """

    summary = (
        item.summary
        or item.text
        or "Not available"
    )

    summary = " ".join(summary.split())

    if len(summary) > summary_limit:
        summary = summary[:summary_limit].rsplit(" ", 1)[0] + "..."

    return f"""
            ARTICLE INDEX: {index}
            Title: {item.title}
            Publisher: {item.publisher or "Unknown"}
            URL: {item.url or item.canonical_url or "Unavailable"}
            Published at: {item.published_at or "Unknown"}
            Known event date: {item.event_date or "Unknown"}
            Summary: {summary}
        """


def _assign_singleton_event(
    item: SourceItem,
    *,
    explanation: str,
) -> SourceItem:
    """
    Megőrzi a cikket önálló eseményként, ha az LLM
    nem tudta megbízhatóan besorolni.
    """

    metadata = dict(item.metadata)

    metadata.setdefault(
        "event_title",
        item.title,
    )

    metadata["event_explanation"] = explanation

    return item.model_copy(
        update={
            "event_group_id": (
                item.event_group_id
                or f"singleton_{item.id}"
            ),
            "metadata": metadata,
        }
    )


async def _group_news_events(
    items: list[SourceItem],
    p: InstrumentProfile,
    req: SecurityInput,
) -> list[SourceItem]:
    """
    Az összegyűjtött releváns cikkeket események szerint
    csoportosítja, a cikkek megtartásával.

    Minden bemeneti cikk pontosan egy event_group_id-t kap.
    """

    if not items:
        return []

    event_chain = llm.with_structured_output(
        NewsEventDeduplication
    )

    candidates = []

    """
    # Hosszabb, részletes cikkleírásokat készít a Gemini promptjához.
    for index, item in enumerate(items):
        candidates.append(
            f'''
                ARTICLE INDEX: {index}

                Title: {item.title}
                Publisher: {item.publisher or "Unknown"}
                URL: {item.url or item.canonical_url or "Unavailable"}
                Published at: {item.published_at or "Unknown"}
                Known event date: {item.event_date or "Unknown"}

                SUMMARY:
                {item.summary or "Not available"}

                ARTICLE TEXT:
                {(item.text or item.summary or "")[:6000]}
                '''
        )
    """
    # Compact articles
    candidates = [
        _compact_article(item, index, summary_limit=800)
        for index, item in enumerate(items)
    ]

    prompt = load_prompt(
        "news_event_deduplication.md",
        instrument_name=p.canonical_name or req.identifier,
        ticker=p.ticker or "",
        isin=p.isin or "",
        issuer=p.issuer or "",
        articles="\n\n".join(candidates),
    )

    result = await event_chain.ainvoke([
        SystemMessage(
            content=load_prompt("system.md")
        ),
        HumanMessage(content=prompt),
    ])

    if result.status != "success":
        raise ValueError(
            "Event grouping unsuccessful: "
            f"{result.status} - {result.message}"
        )

    # --------------------------------------------------
    # 1. Az LLM által visszaadott indexek validálása
    # --------------------------------------------------

    expected_indices = set(range(len(items)))
    received_indices = []
    event_ids = set()

    for group in result.event_groups:

        # Üres csoportot figyelmen kívül hagyunk.
        # Az esetleg kimaradó cikkeket később külön kezeljük.
        if not group.article_indices:
            print(
                f"Ignoring empty event group: {group.event_id}"
            )
            continue

        # Az eseményazonosító nem lehet üres vagy ismétlődő.
        if not group.event_id or not group.event_id.strip():
            raise ValueError(
                "Empty event group ID returned by LLM."
            )

        if group.event_id in event_ids:
            raise ValueError(
                f"Duplicate event ID: {group.event_id}"
            )

        event_ids.add(group.event_id)

        # Érvénytelen vagy tartományon kívüli indexek ellenőrzése.
        invalid_indices = [
            index
            for index in group.article_indices
            if (
                type(index) is not int
                or index < 0
                or index >= len(items)
            )
        ]

        if invalid_indices:
            raise ValueError(
                "Invalid article indices returned by LLM: "
                f"{invalid_indices}"
            )

        received_indices.extend(
            group.article_indices
        )

    # Egy cikk sem szerepelhet több eseménycsoportban.
    if len(received_indices) != len(set(received_indices)):
        raise ValueError(
            "An article was assigned to multiple event groups."
        )

    # --------------------------------------------------
    # 2. A kihagyott cikkek azonosítása
    # --------------------------------------------------

    missing_indices = sorted(
        expected_indices - set(received_indices)
    )

    if missing_indices:
        print(
            f"Event grouping omitted {len(missing_indices)} "
            "article(s). Preserving them as singleton events."
        )

    # --------------------------------------------------
    # 3. Az eseményazonosítók hozzárendelése
    # --------------------------------------------------

    grouped_items = list(items)

    for group in result.event_groups:

        if not group.article_indices:
            continue

        for index in group.article_indices:

            grouped_items[index] = (
                grouped_items[index].model_copy(
                    update={
                        "event_group_id": group.event_id,
                        "event_date": (
                            grouped_items[index].event_date
                            or group.event_date
                        ),
                        "metadata": {
                            **grouped_items[index].metadata,
                            "event_title": group.event_title,
                            "event_explanation": group.explanation,
                        },
                    }
                )
            )

    # --------------------------------------------------
    # 4. A kihagyott cikkek megőrzése
    # --------------------------------------------------

    for index in missing_indices:

        grouped_items[index] = _assign_singleton_event(
            grouped_items[index],
            explanation=(
                "The event-grouping model did not assign this "
                "article to a group. It was preserved as a "
                "standalone article."
            ),
        )

    return grouped_items


async def _group_news_events_incrementally(
    items: list[SourceItem],
    new_items: list[SourceItem],
    p: InstrumentProfile,
    req: SecurityInput,
) -> list[SourceItem]:
    """
        A függvény a korábban már csoportosított események reprezentánsait 
        (nem az összes korábbi cikket, csak eseményenként egyet) és az új cikkeket kapja meg.
    """

    if not new_items:
        return items

    # --------------------------------------------------
    # 1. A már meglévő eseménycsoportok összegyűjtése
    # --------------------------------------------------

    # Minden korábbi eseményhez eltároljuk,
    # hogy az items listában mely cikkek tartoznak hozzá.
    existing_groups = {}

    for index, item in enumerate(items):
        event_id = item.event_group_id or item.id
        existing_groups.setdefault(event_id, []).append(index)

    # --------------------------------------------------
    # 2. Egy reprezentatív cikk kiválasztása eseményenként
    # --------------------------------------------------

    representatives = []
    representative_groups = []

    for event_id, member_indices in existing_groups.items():

        # A legtöbb szöveges információt tartalmazó cikket
        # választjuk reprezentánsnak.
        representative_index = max(
            member_indices,
            key=lambda i: len(
                items[i].text or items[i].summary or ""
            ),
        )

        representatives.append(items[representative_index])

        # Megőrizzük, hogy az adott reprezentáns
        # az eredeti items lista mely cikkeihez tartozik.
        representative_groups.append(member_indices)

    # --------------------------------------------------
    # 3. Az LLM bemenetének összeállítása
    # --------------------------------------------------

    # Nem küldjük el újra az összes korábbi cikket.
    # Eseményenként csak egy reprezentatív cikket küldünk,
    # majd hozzáfűzzük az új keresési kör releváns cikkeit.
    candidates = representatives + new_items

    # A meglévő eseménycsoportosító függvény végzi
    # a tényleges eseménybesorolást.
    grouped_candidates = await _group_news_events(
        candidates,
        p,
        req,
    )

    # --------------------------------------------------
    # 4. A korábbi cikkek eseményazonosítóinak frissítése
    # --------------------------------------------------

    # Az eredeti cikklistáról másolatot készítünk.
    # Így az eredeti SourceItem objektumokat nem módosítjuk.
    updated_items = list(items)

    for index, member_indices in enumerate(representative_groups):

        # Az LLM által újracsoportosított reprezentatív cikk.
        representative = grouped_candidates[index]

        # A reprezentánshoz tartozó ÖSSZES korábbi cikket
        # ugyanahhoz az új eseménycsoporthoz rendeljük.
        #
        # Például:
        # - az eredeti 0. és 1. cikk event_A csoportban volt;
        # - az LLM az eseményt most event_X azonosítóval
        #   jelölte meg;
        # - ezért mindkét korábbi cikk event_group_id értékét
        #   event_X-re kell frissíteni.
        #
        # Erre azért van szükség, mert az LLM csak a
        # reprezentatív cikket látta, az esemény többi
        # korábbi cikkét nem.
        #
        # Ha ezt nem tennénk meg, ugyanaz az esemény
        # több különböző azonosítóval szerepelne, és a
        # rendszer tévesen több eseménynek számolhatná.

        for member_index in member_indices:

            updated_items[member_index] = (
                updated_items[member_index].model_copy(
                    update={

                        # Az új eseményazonosítót minden
                        # korábbi cikk megkapja.
                        "event_group_id": representative.event_group_id,

                        # A korábbi cikk saját eseménydátumát
                        # megtartjuk, ha rendelkezésre áll.
                        # Ha nincs, átvesszük a reprezentánsét.
                        "event_date": (
                            updated_items[member_index].event_date
                            or representative.event_date
                        ),

                        # Megőrizzük a korábbi metadata mezőket,
                        # de az esemény címét és magyarázatát
                        # frissítjük az LLM új eredménye alapján.
                        "metadata": {
                            **updated_items[member_index].metadata,
                            **{
                                key: representative.metadata[key]
                                for key in (
                                    "event_title",
                                    "event_explanation",
                                )
                                if key in representative.metadata
                            },
                        },
                    }
                )
            )

    # --------------------------------------------------
    # 5. Az új cikkek hozzáadása
    # --------------------------------------------------

    # A grouped_candidates lista első elemei a korábbi
    # események reprezentánsai, ezeket már feldolgoztuk.
    #
    # A lista további elemei az új keresési kör cikkei.
    # Ezeket hozzáadjuk a korábbi cikkekhez, immár
    # az LLM által meghatározott event_group_id értékkel.
    updated_items.extend(
        grouped_candidates[len(representatives):]
    )

    return updated_items


def _build_event_evidence(
    items: list[SourceItem],
) -> str:
    """
    Eseményenként rendezi a cikkeket.
    Minden cikket és forrást megőriz, de csak rövid
    összefoglalót küld a végső elemzésnek.
    """

    groups = {}

    for item in items:
        event_id = item.event_group_id or item.id
        groups.setdefault(event_id, []).append(item)

    output = []

    for event_id, event_items in groups.items():
        first = event_items[0]

        event_title = first.metadata.get(
            "event_title",
            first.title,
        )

        event_date = (
            first.event_date
            or first.published_at
            or "Unknown"
        )

        output.append(
            f"""
                EVENT ID: {event_id}
                Event: {event_title}
                Event date: {event_date}
                Number of articles: {len(event_items)}

                SOURCES:
            """
        )

        for item in event_items:
            summary = (
                item.summary
                or item.text
                or "Not available"
            )

            summary = " ".join(summary.split())

            if len(summary) > 1000:
                summary = summary[:1000].rsplit(" ", 1)[0] + "..."

            output.append(
                f"""
                    Title: {item.title}
                    Publisher: {item.publisher or "Unknown"}
                    URL: {item.url or item.canonical_url or "Unavailable"}
                    Published at: {item.published_at or "Unknown"}
                    Summary: {summary}
                """
            )

    return "\n".join(output)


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

    # Legalább ennyi releváns hírt szeretnénk találni.
    min_relevant_events = 1

    # Az összes releváns találatot megőrizzük.
    items = []

    # A legtágabb keresési szint dátumát is nyilvántartjuk.
    widest_days_searched = req.lookback_days

    # Relevanciaszűrő LLM.
    relevance_chain = llm.with_structured_output(
        NewsRelevanceSelection
    )

    for days, queries in search_tiers:

        widest_days_searched = max(
            widest_days_searched,
            days,
        )

        # start_date és end_date a Yahoo és Finnhub számára date objektum;
        # start a Tavily számára ISO dátumszöveg.
        start_date = (
            datetime.now(timezone.utc)
            - timedelta(days=days)
        ).date()

        end_date = datetime.now(timezone.utc).date()

        start = start_date.isoformat()


        # --------------------------------------------------
        # 1. Yahoo + Finnhub hírek
        # --------------------------------------------------

        news_result = await news_provider.get_news(
            p,
            start_date=start_date,
            end_date=end_date,
        )

        found_items = list(news_result.items)

        errors.extend(news_result.errors)

        provider_counts = Counter(
            item.metadata.get("provider", "unknown")
            for item in found_items
        )

        print("\nNEWS PROVIDER COUNTS:")
        print(f"Yahoo: {provider_counts.get('yahoo', 0)}")
        print(f"Finnhub: {provider_counts.get('finnhub', 0)}")
        print(f"Total: {len(found_items)}")


        # --------------------------------------------------
        # 2. Tavily keresés
        # --------------------------------------------------

        batches = []

        if queries:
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

        for query, batch in zip(queries, batches):

            if isinstance(batch, Exception):
                errors.append(
                    f"Tavily search error ({query}): {batch}"
                )
                continue

            print(f"\nQUERY: {query}")

            for item in batch:
                print(
                    f"TITLE: {item.title}\n"
                    f"PUBLISHER: {item.publisher}\n"
                    f"SCORE: {item.relevance}\n"
                    f"URL: {item.url}\n"
                )

            found_items.extend(batch)


        # --------------------------------------------------
        # 3. Deduplikáció
        # --------------------------------------------------

        found_items = _deduplicate_source_items(
            found_items
        )


        # --------------------------------------------------
        # 4. Publikálási dátum szerinti szűrés
        # --------------------------------------------------

        before_date_filter = len(found_items)

        (
            found_items,
            missing_date_count,
            outside_date_range_count,
        ) = _filter_news_by_published_date(
            found_items,
            start_date=start_date,
            end_date=end_date,
        )

        print(
            f"\nDate filtering: "
            f"{len(found_items)} kept from {before_date_filter}"
        )

        print(
            f"Missing publication date: {missing_date_count}"
        )

        print(
            f"Outside date range: {outside_date_range_count}"
        )

        # --------------------------------------------------
        # 5. Domain, URL és tartalom alapú szűrés
        # --------------------------------------------------

        filtered_items = []

        for item in found_items:

            url = item.url or item.canonical_url or ""

            parsed_url = urlsplit(url)

            hostname = (
                parsed_url.hostname or ""
            ).lower()

            path = parsed_url.path.lower()

            # Domain kizárása.
            if any(
                hostname == domain
                or hostname.endswith("." + domain)
                for domain in EXCLUDED_DOMAINS
            ):
                continue

            # Nem hír jellegű URL-ek kizárása.
            if any(
                pattern in path
                for pattern in EXCLUDED_URL_PATTERNS
            ):
                continue

            # Túl rövid tartalom kizárása.
            content = "\n".join(
                part
                for part in (
                    item.summary,
                    item.text,
                )
                if part
            ).strip()

            if len(content) < 60:
                continue

            filtered_items.append(item)

        print(
            f"\nFiltered news: {len(filtered_items)} "
            f"from {len(found_items)} results"
        )

        # --------------------------------------------------
        # 6. LLM-alapú relevanciaértékelés
        # --------------------------------------------------

        relevant_items = []
        selected_indices = []

        if filtered_items:

            candidates = []

            """
            # Hosszabb, részletes cikkleírásokat készít a Gemini promptjához.
            for index, item in enumerate(filtered_items):
                candidates.append(
                    f'''
                        ARTICLE INDEX: {index}

                        Title: {item.title}
                        Publisher: {item.publisher or "Unknown"}
                        Source type: {item.source_type}
                        URL: {item.url or item.canonical_url or "Unavailable"}
                        Published at: {item.published_at or "Unknown"}
                        Known event date: {item.event_date or "Unknown"}
                        Search relevance score: {item.relevance}

                        SUMMARY:
                        {item.summary or "Not available"}

                        ARTICLE TEXT:
                        {(item.text or item.summary or "")[:6000]}
                    '''
                )
            """
            
            # Compact articles
            candidates = [
                _compact_article(item, index, summary_limit=1200)
                for index, item in enumerate(filtered_items)
            ]

            prompt = load_prompt(
                "news_relevance_filter.md",
                instrument_name=p.canonical_name or req.identifier,
                ticker=p.ticker or "",
                isin=p.isin or "",
                issuer=p.issuer or "",
                articles="\n\n".join(candidates),
            )

            # Debug: a Gemini-nek küldött tényleges tartalom.
            """
            print("\n" + "=" * 80)
            print("ARTICLES SENT TO GEMINI")
            print("=" * 80)

            for index, item in enumerate(filtered_items):
                print(f"\nARTICLE INDEX: {index}")
                print(f"TITLE: {item.title}")
                print(f"PUBLISHER: {item.publisher or 'Unknown'}")
                print(f"URL: {item.url or 'Unavailable'}")
                print(f"SUMMARY: {item.summary or 'Not available'}")
                print(
                    "ARTICLE TEXT: "
                    f"{(item.text or item.summary or '')[:6000]}"
                )
                print("-" * 80)
            """
            print("\nGEMINI RELEVANCE FILTER STARTING")

            try:
                relevance_result = await relevance_chain.ainvoke([
                    SystemMessage(
                        content=load_prompt("system.md")
                    ),
                    HumanMessage(content=prompt),
                ])

                print("\nGEMINI RELEVANCE RESULT:")
                print(relevance_result.model_dump_json(indent=2))

                # 1. Státusz ellenőrzése.
                allowed_statuses = {
                    "success",
                    "missing_input",
                    "insufficient_information",
                    "error",
                }

                if relevance_result.status not in allowed_statuses:
                    raise ValueError(
                        f"Unknown relevance status: "
                        f"{relevance_result.status}"
                    )

                if relevance_result.status != "success":
                    raise ValueError(
                        "Relevance evaluation unsuccessful: "
                        f"{relevance_result.message}"
                    )

                # 2. A ténylegesen értékelt cikkek számának ellenőrzése.
                if relevance_result.evaluated_articles != len(filtered_items):
                    raise ValueError(
                        "Relevance evaluation count mismatch: "
                        f"expected {len(filtered_items)}, "
                        f"received {relevance_result.evaluated_articles}"
                    )

                # 3. Indexek validálása.
                selected_indices = relevance_result.relevant_indices

                # Duplikált indexek ellenőrzése.
                if len(selected_indices) != len(set(selected_indices)):
                    raise ValueError(
                        "Duplicate article indices returned by LLM."
                    )

                # Típus és tartomány ellenőrzése.
                invalid_indices = [
                    index
                    for index in selected_indices
                    if (
                        not isinstance(index, int)
                        or isinstance(index, bool)
                        or index < 0
                        or index >= len(filtered_items)
                    )
                ]

                if invalid_indices:
                    raise ValueError(
                        "Invalid article indices returned by LLM: "
                        f"{invalid_indices}"
                    )

                # 4. Minden relevánsnak jelölt cikk kiválasztása.
                relevant_items = [
                    filtered_items[index]
                    for index in selected_indices
                ]

            except Exception as exc:
                errors.append(
                    f"News relevance evaluation error "
                    f"(tier: {days} days): {exc}"
                )

                print(
                    f"Relevance evaluation failed: {exc}"
                )

                # Sikertelen értékelés esetén nem fogadunk el cikket.
                relevant_items = []
                selected_indices = []

            print("\nSELECTED RELEVANT ARTICLES:")

            for index in selected_indices:
                item = filtered_items[index]

                print(
                    f"INDEX: {index}\n"
                    f"TITLE: {item.title}\n"
                    f"PUBLISHER: {item.publisher}\n"
                    f"URL: {item.url or item.canonical_url}\n"
                    f"{'-' * 80}"
                )

        # --------------------------------------------------
        # 7. Korábbi cikkek frissítése és új cikkek elkülönítése
        # --------------------------------------------------

        existing_positions = {
            _source_dedup_key(item): index
            for index, item in enumerate(items)
        }

        new_items = []

        for item in relevant_items:

            key = _source_dedup_key(item)

            if key in existing_positions:

                # A korábban megtalált cikket frissítjük,
                # ha az új találat több információt tartalmaz.
                position = existing_positions[key]

                items[position] = _merge_source_items(
                    items[position],
                    item,
                )

            else:

                existing_positions[key] = len(items)

                new_items.append(item)

        # --------------------------------------------------
        # 8. Eseményszintű inkrementális csoportosítás
        # --------------------------------------------------

        event_group_count = None

        try:
            items = await _group_news_events_incrementally(
                items,
                new_items,
                p,
                req,
            )

            event_group_count = len({
                item.event_group_id
                for item in items
                if item.event_group_id
            })


        except Exception as exc:
            errors.append(
                f"News event grouping error "
                f"(tier: {days} days): {exc}"
            )

            print(
                f"Event grouping failed: {exc}"
            )

            # --------------------------------------------------
            # Fallback: az új releváns cikkek megőrzése
            # --------------------------------------------------

            # Ha az eseménycsoportosítás teljesen sikertelen,
            # az új releváns cikkeket különálló eseményként
            # megtartjuk.
            #
            # A korábban összegyűjtött items elemeket nem dobjuk el.

            for item in new_items:
                items.append(
                    _assign_singleton_event(
                        item,
                        explanation=(
                            "Event grouping failed. "
                            "The article was preserved as "
                            "a standalone item."
                        ),
                    )
                )

            # A fallback után is kiszámítjuk az események számát,
            # hogy a keresési ciklus helyesen tudjon továbbhaladni.
            event_group_count = len({
                item.event_group_id
                for item in items
                if item.event_group_id
            })

            print(
                f"Fallback preserved {len(new_items)} "
                "new article(s) as standalone events."
            )

        # --------------------------------------------------
        # 9. Egyedi események számának ellenőrzése
        # --------------------------------------------------

        print(
            f"Total relevant articles: {len(items)}"
        )

        print(
            f"Total unique events: "
            f"{event_group_count if event_group_count is not None else 'unknown'}"
        )

        if (
            event_group_count is not None
            and event_group_count >= min_relevant_events
        ):
            print(
                "Minimum unique event count reached. "
                "Stopping search."
            )
            break

        print(
            "Not enough verified unique events. "
            "Expanding search to the next tier."
        )


    # --------------------------------------------------
    # 10. Hírek végleges elemzése
    # --------------------------------------------------

    if items:

        chain = llm.with_structured_output(
            NewsAnalysis
        )

        
        # Hosszabb, részletes cikkleírásokat készít a Gemini promptjához.
        articles = []

        for index, item in enumerate(items, start=1):

            articles.append(
                f'''
                    ARTICLE {index}

                    Title: {item.title}
                    Publisher: {item.publisher or "Unknown"}
                    URL: {item.url or item.canonical_url or "Unavailable"}
                    Published at: {item.published_at or "Unknown"}

                    SUMMARY:
                    {item.summary or "Not available"}

                    FULL ARTICLE TEXT:
                    {item.text or "Not available"}
                '''
            )
        

        # Események szerinti rövid összefoglalók küldése
        #articles = _build_event_evidence(items)

        analysis_start = (
            datetime.now(timezone.utc)
            - timedelta(days=widest_days_searched)
        ).date().isoformat()

        prompt = load_prompt(
            "news_analysis.md",
            instrument_name=(p.canonical_name or req.identifier),
            ticker_or_isin=(p.ticker or p.isin or req.identifier),
            start_date=analysis_start,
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
                "No relevant news found in the searched sources.",
                f"Search expanded up to {widest_days_searched} days.",
            ]
        )

    return {
        "source_items": [
            item.model_dump(mode="json")
            for item in items
        ],
        "news_analysis": analysis.model_dump(mode="json"),
        "errors": errors,
        "current_stage": "news_analyzed",
    }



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



def after_hypotheses(state: GraphState):
    hs = HypothesisSet.model_validate(
        state["hypothesis_set"]
    )

    return "signals" if hs.hypotheses else "skip_signals"


def skip_signal_hunt(state: GraphState):
    return {
        "signal_analysis": SignalAnalysis(
            coverage_notes=[
                "Signal search skipped because no research hypotheses were generated."
            ],
        ).model_dump(mode="json"),
        "current_stage": "signals_skipped",
    }




async def hunt_signals(state: GraphState):
    req = SecurityInput.model_validate(state["request"])
    hs = HypothesisSet.model_validate(state["hypothesis_set"])
    p = InstrumentProfile.model_validate(state["instrument"])

    errors = list(state.get("errors", []))

    start = (
        datetime.now(timezone.utc)
        - timedelta(days=req.lookback_days)
    ).date().isoformat()

    # --------------------------------------------------
    # 1. Keresési lekérdezések összeállítása
    # --------------------------------------------------

    query_map = []

    for hypothesis in hs.hypotheses:
        queries = _unique_queries(hypothesis.search_queries)

        query_map.append({
            "hypothesis_id": hypothesis.id,
            "queries": queries,
        })

    # Maximum 40 keresés, hipotézisenként arányosan elosztva.
    selected_queries = []

    max_total_queries = 40
    max_rounds = max(
        (len(item["queries"]) for item in query_map),
        default=0,
    )

    for round_index in range(max_rounds):
        for item in query_map:
            queries = item["queries"]

            if round_index < len(queries):
                selected_queries.append(
                    (
                        item["hypothesis_id"],
                        queries[round_index],
                    )
                )

                if len(selected_queries) >= max_total_queries:
                    break

        if len(selected_queries) >= max_total_queries:
            break

    # --------------------------------------------------
    # 2. Keresések végrehajtása
    # --------------------------------------------------

    batches = await asyncio.gather(
        *[
            search.search(
                query,
                start_date=start,
            )
            for _, query in selected_queries
        ],
        return_exceptions=True,
    )

    # --------------------------------------------------
    # 3. Találatok hipotézisenkénti csoportosítása
    # --------------------------------------------------

    grouped = {
        hypothesis.id: {}
        for hypothesis in hs.hypotheses
    }

    successful_queries = set()

    for (hypothesis_id, query), batch in zip(
        selected_queries,
        batches,
    ):
        if isinstance(batch, Exception):
            errors.append(
                f"Signal search error "
                f"({hypothesis_id}, {query}): {batch}"
            )
            continue

        successful_queries.add(hypothesis_id)

        hypothesis_items = grouped[hypothesis_id]

        for item in batch:
            key = _source_dedup_key(item)

            if key in hypothesis_items:
                existing_item, original_query = (
                    hypothesis_items[key]
                )

                hypothesis_items[key] = (
                    _merge_source_items(existing_item, item),
                    original_query,
                )
            else:
                hypothesis_items[key] = (
                    item,
                    query,
                )

    # --------------------------------------------------
    # 4. A keresési eredmények előkészítése az LLM számára
    # --------------------------------------------------

    search_results = []

    for hypothesis in hs.hypotheses:
        entries = grouped[hypothesis.id]

        for item, query in entries.values():
            search_results.append({
                "hypothesis_id": hypothesis.id,
                "query": query,
                "source": item.model_dump(
                    mode="json"
                ),
            })

    # --------------------------------------------------
    # 5. Signal analysis prompt betöltése
    # --------------------------------------------------

    prompt = load_prompt(
        "signal_analysis.md",
        instrument_name=(
            p.canonical_name
            or req.identifier
        ),
        hypotheses=hs.model_dump_json(
            indent=2
        ),
        search_results="\n".join(
            str(item)
            for item in search_results
        ),
    )

    system_prompt = load_prompt("system.md")

    # --------------------------------------------------
    # 6. Strukturált bizonyítékértékelés
    # --------------------------------------------------

    chain = llm.with_structured_output(
        SignalAnalysis
    )

    analysis = await chain.ainvoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=prompt),
    ])

    # --------------------------------------------------
    # 7. A frekvenciametrikák determinisztikus számítása
    # --------------------------------------------------

    frequency = []

    for hypothesis in hs.hypotheses:
        hypothesis_signals = [
            signal
            for signal in analysis.signals
            if signal.hypothesis_id == hypothesis.id
        ]

        # Egyedi források.
        unique_sources = set()

        for signal in hypothesis_signals:
            if signal.publisher:
                source_key = (
                    signal.publisher.casefold().strip()
                )
            elif signal.url:
                source_key = (
                    urlsplit(signal.url).netloc.lower()
                )
            else:
                source_key = signal.id

            unique_sources.add(source_key)

        # Független események.
        independent_events = {
            signal.independent_event_id or signal.id
            for signal in hypothesis_signals
        }

        # Támogató és cáfoló jelek.
        supporting_signals = sum(
            signal.stance == "supporting"
            for signal in hypothesis_signals
        )

        contradicting_signals = sum(
            signal.stance == "contradicting"
            for signal in hypothesis_signals
        )

        # Elérhető publikációs dátumok.
        published_dates = [
            signal.published_at
            for signal in hypothesis_signals
            if signal.published_at is not None
        ]

        # Napi megjelenések.
        daily_counts = {}

        for published_at in published_dates:
            day = published_at.date().isoformat()

            daily_counts[day] = (
                daily_counts.get(day, 0) + 1
            )

        frequency.append(
            FrequencyMetric(
                hypothesis_id=hypothesis.id,
                raw_mentions=len(hypothesis_signals),
                unique_sources=len(unique_sources),
                independent_events=len(independent_events),
                supporting_signals=supporting_signals,
                contradicting_signals=contradicting_signals,
                first_seen=(
                    min(published_dates)
                    if published_dates
                    else None
                ),
                last_seen=(
                    max(published_dates)
                    if published_dates
                    else None
                ),
                daily_counts=daily_counts,
            )
        )

    # --------------------------------------------------
    # 8. Lefedettség és hiányzó találatok
    # --------------------------------------------------

    not_found = list(analysis.not_found)

    for hypothesis in hs.hypotheses:
        hypothesis_signals = [
            signal
            for signal in analysis.signals
            if signal.hypothesis_id == hypothesis.id
        ]

        if not hypothesis_signals:
            note = (
                f"{hypothesis.id}: "
                "Not found in searched sources."
            )

            if note not in not_found:
                not_found.append(note)

    coverage_notes = list(analysis.coverage_notes)

    coverage_notes.append(
        f"{len(selected_queries)} targeted queries attempted."
    )

    coverage_notes.append(
        f"{len(search_results)} unique "
        "hypothesis-result pairs evaluated."
    )

    coverage_notes.append(
        f"{len(errors)} search errors occurred."
    )

    coverage_notes.append(
        "Frequency metrics were calculated "
        "from the evaluated signals."
    )

    # --------------------------------------------------
    # 9. Végleges SignalAnalysis
    # --------------------------------------------------

    result = SignalAnalysis(
        signals=analysis.signals,
        frequency=frequency,
        coverage_notes=coverage_notes,
        not_found=not_found,
    )

    return {
        "signal_analysis": result.model_dump(
            mode="json"
        ),
        "errors": errors,
        "current_stage": "signals_analyzed",
    }



async def make_report(state: GraphState):
    # --------------------------------------------------
    # 1. Input adatok validálása
    # --------------------------------------------------

    p = InstrumentProfile.model_validate(
        state["instrument"]
    )

    m = MarketData.model_validate(
        state["market_data"]
    )

    n = NewsAnalysis.model_validate(
        state["news_analysis"]
    )

    h = HypothesisSet.model_validate(
        state["hypothesis_set"]
    )

    s = SignalAnalysis.model_validate(
        state["signal_analysis"]
    )

    errors = list(state.get("errors", []))

    # --------------------------------------------------
    # 2. Riport elkészítése
    # --------------------------------------------------

    markdown_report = build_markdown(
        p,
        m,
        n,
        h,
        s,
    )

    # --------------------------------------------------
    # 3. Workflow hibák hozzáadása
    # --------------------------------------------------

    if errors:
        markdown_report += "\n\n## 8. Workflow hibák\n"

        for error in errors:
            markdown_report += f"\n- {error}"

    # --------------------------------------------------
    # 4. Eredmény visszaadása
    # --------------------------------------------------

    return {
        "markdown_report": markdown_report,
        "current_stage": "completed",
    }



def build_graph(checkpointer=None):
    g = StateGraph(GraphState)

    # --------------------------------------------------
    # 1. Node-ok regisztrálása
    # --------------------------------------------------

    g.add_node(
        "resolve",
        resolve_instrument,
    )

    g.add_node(
        "news",
        collect_news,
    )

    g.add_node(
        "hypotheses",
        generate_hypotheses,
    )

    g.add_node(
        "signals",
        hunt_signals,
    )

    g.add_node(
        "skip_signals",
        skip_signal_hunt,
    )

    g.add_node(
        "report",
        make_report,
    )

    # --------------------------------------------------
    # 2. Kezdőpont
    # --------------------------------------------------

    g.set_entry_point("resolve")

    # --------------------------------------------------
    # 3. Instrumentumazonosítás utáni elágazás
    # --------------------------------------------------

    g.add_conditional_edges(
        "resolve",
        after_resolution,
        {
            "stop": END,
            "continue": "news",
        },
    )

    # --------------------------------------------------
    # 4. Hírek -> hipotézisek
    # --------------------------------------------------

    g.add_edge(
        "news",
        "hypotheses",
    )

    # --------------------------------------------------
    # 5. Hipotézisek utáni elágazás
    # --------------------------------------------------

    g.add_conditional_edges(
        "hypotheses",
        after_hypotheses,
        {
            "signals": "signals",
            "skip_signals": "skip_signals",
        },
    )

    # --------------------------------------------------
    # 6. Jelvadászat vagy kihagyás -> riport
    # --------------------------------------------------

    g.add_edge(
        "signals",
        "report",
    )

    g.add_edge(
        "skip_signals",
        "report",
    )

    # --------------------------------------------------
    # 7. Workflow lezárása
    # --------------------------------------------------

    g.add_edge(
        "report",
        END,
    )

    return g.compile(
        checkpointer=checkpointer,
    )
