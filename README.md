# Financial Intelligence Agent

LangGraph-alapú pénzügyi kutatóagent részvényekhez, ETF-ekhez, kötvényekhez és egyéb értékpapírokhoz.

## Indítás
- Python 3.12+
- `python -m venv .venv && source .venv/bin/activate`
- `pip install -e '.[dev]'`
- `.env.example` másolása `.env` néven, kulcsok kitöltése
- `uvicorn app.api:app --reload`

A provider osztályok kezdetben adapter-interfészek és demo implementációk. Éles használathoz a kiválasztott kereső-, pénzügyi és közösségi API-kat be kell kötni. A kvóták, díjak, licencek és endpointok szolgáltatónként eltérnek.

`POST /research` például:
```json
{"identifier":"AAPL","lookback_days":7,"include_social":true}
```

A workflow sorrendjét a LangGraph kódja kényszeríti ki, nem a prompt. A riport információs célú, nem befektetési ajánlás. A pletyka nem tény; a keresési említésszám nem az internet összes említésének száma.
