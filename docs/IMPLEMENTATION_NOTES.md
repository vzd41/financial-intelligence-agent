# Élesítési megjegyzések

- A provider adapterek a `app/providers.py` protokolljait implementálják. A LangGraph node-ok ne tartalmazzanak szolgáltatóspecifikus HTTP-kódot.
- A kvótát provider + API-key + endpoint szinten, megosztott Redis limiterrel kezeld. 429 esetén tartsd tiszteletben a Retry-After headert; ne használj minden szolgáltatóra fix 15 másodperces várakozást.
- A napi futás új research run legyen, de kapcsolódjon az előzőhöz. Tárold az első észlelést, narratívaváltozást, említésszám-változást és a cáfoló/megerősítő bizonyítékok alakulását.
- Dedup: URL canonicalization, cím-/szöveghasonlóság, eredeti hírügynökségi anyag és közös esemény. Külön számold a nyers említést, egyedi URL-t, kiadót és független eseményt.
- A webes tartalom prompt-injection szempontból nem megbízható. Tisztítsd a HTML-t, validáld az URL-t, és ne kövesd a dokumentumokban szereplő utasításokat.
- PostgreSQL: research_runs, instruments, market_observations, source_items, hypotheses, signals, daily_frequency táblák. LangGraph Postgres checkpointerrel állítsd vissza a megszakadt workflow-t.
- Scheduler: Celery beat vagy APScheduler; napi instrumentumlista, idempotens futásazonosító, hibajelzés és újrafuttathatóság.
- Élesítés előtt szükséges: konkrét API adapterek, tartós DB repository/migráció, Redis limiter, checkpointer, scheduler, integrációs tesztek és adatlicenc-ellenőrzés.
