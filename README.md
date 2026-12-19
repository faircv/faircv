# FairCV

Piattaforma di selezione del personale equa e trasparente: i CV vengono anonimizzati, valutati da
uno Screener AI e i candidati idonei fanno un colloquio in chat con un Interviewer AI. Il recruiter vede una
graduatoria anonima; chi supera il colloquio AI ottiene in automatico un colloquio dal vivo, e nome e CV diventano visibili al recruiter solo 1 ora prima (log di audit). Regola anti-ghosting: un recruiter
con esiti in ritardo da più di 30 giorni viene sospeso (non può pubblicare annunci) e si riattiva da solo appena li invia.

Progetto 46 – Andrea, Santolo, Giuseppe, Felice.

## Stack
- **Backend:** Python 3.12+, FastAPI, SQLAlchemy 2, PostgreSQL 16
- **Agenti AI:** Google Gemini (`google-genai`), PyMuPDF, spaCy
- **Frontend:** React 19 + TypeScript + Vite
- **Database:** PostgreSQL in Docker

## Struttura
```
backend/
  app/
    main.py            avvio FastAPI e registrazione delle rotte
    config.py          lettura del file .env
    models.py          SCHEMA DEL DATABASE (tabelle)
    schemas.py         CONTRATTO API (modelli Pydantic)
    routers/           auth, jobs, applications (candidato), recruiter, interview (WebSocket), system
    agents/            contracts.py (contratto agenti), anonymizer, screener, interviewer, orchestrator, gemini_client, fakes
    services/          clock (orologio simulato), scheduler (30 giorni), email (simulate), storage (cifratura), pdf, audit
    seed.py            dati di prova
  tests/               test end-to-end (SQLite, agenti finti)
frontend/
  src/api/             types.ts (contratto lato frontend) e client.ts
  src/pages/           login, annunci, candidato, colloquio, recruiter
docs/                  API.md, DATABASE.md, AGENTI.md, schema.sql
docker-compose.yml     PostgreSQL
.env.example           modello per il file .env (chiave Gemini ecc.)
```

## Avvio in locale
Prerequisiti: Git, Python 3.12+, Node.js 20+, Docker Desktop.

```bash
# 1. Configurazione (una volta sola)
cp .env.example .env          # su Windows: copy .env.example .env
#    poi apri .env e compila GEMINI_API_KEY, JWT_SECRET, CV_ENCRYPTION_KEY

# 2. Database
docker compose up -d

# 3. Backend  (terminale 1)
cd backend
python -m venv .venv
source .venv/bin/activate     # su Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m spacy download it_core_news_sm
python -m app.seed            # utenti di prova, password: password123
uvicorn app.main:app --reload # http://localhost:8000/docs

# 4. Frontend  (terminale 2)
cd frontend
npm install
npm run dev                   # http://localhost:5173
```

Utenti di prova: `admin@faircv.it`, `recruiter@faircv.it`, `candidato@faircv.it` (password `password123`).
Con l'utente admin c'è il **Pannello demo**: orologio simulato (+31 giorni), regola dei 30 giorni ed e-mail simulate.

Senza `GEMINI_API_KEY` il backend usa agenti finti (risposte `[FAKE]`): utile per lavorare sul frontend.

## Test
```bash
cd backend
pytest
```

## Divisione dei compiti
| | Moduli |
|---|---|
| **Andrea** | `main.py`, `models.py`, `routers/auth.py`, `routers/jobs.py`, `services/scheduler.py`, `services/email.py`, feed XML |
| **Santolo** | `agents/screener.py`, `agents/interviewer.py`, `agents/orchestrator.py`, `agents/gemini_client.py` |
| **Giuseppe** | `agents/anonymizer.py` (affinare i 3 livelli), `services/storage.py`, cancellazione dati, `routers/recruiter.py` (svelamento + audit) |
| **Felice** | `frontend/` (grafica, informativa AI completa, pagina annuncio) |

## Regole del gruppo
- Non caricare mai il file `.env` (contiene la chiave Gemini).
- Un branch per funzionalità (`feature/screener`, `feature/chat-ui`...), poi pull request su `main`.
- Se cambiate il contratto API, aggiornate insieme `backend/app/schemas.py`, `frontend/src/api/types.ts` e `docs/API.md`.
