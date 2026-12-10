# RAG setup: filings + local LLM

This adds the RAG part of the QuantLens proposal. SEC filings are split into
paragraph chunks, embedded locally with `all-MiniLM-L6-v2`, and stored in Postgres
with pgvector (`doc_chunk`). Questions are answered by a local Ollama model
(`llama3`) that cites the filing passages it used. It also adds:

- `strategy_metrics`: an audit trail of every pivot, next-day, screener and index-event result
- `rag_query`: a log of every question and its answer
- User roles: **retail** (default), **premium** (ML tools + RAG) and **admin** (ingestion)
- `run_market_loop`: refreshes prices and emits Signal rows (index events, volume spikes, pivot breakouts)
- UI: an **Ask Hermes** button on every Signal card and a new **Filing Research** page

Everything runs on localhost. Nothing is sent to a cloud API.

## 1. Pull and install (everyone)

```bash
git pull
cd backend_django
pip install -r requirements.txt
```

`sentence-transformers` installs PyTorch. On Windows/Linux, a CPU-only build is much smaller:
`pip install torch --index-url https://download.pytorch.org/whl/cpu`, then run the line above.

## 2. Settings (everyone)

Add these lines to `backend_django/trading_back/.env` (see `.env.example`):

```
SEC_USER_AGENT="QuantLens student project your.email@school.edu"
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=llama3
```

SEC rejects requests that don't send a name and email in `SEC_USER_AGENT`.

## 3. Database (everyone)

```bash
cd backend_django
docker compose up -d                 # same pgvector/pgvector:pg16 container as before
cd trading_back
python manage.py migrate             # 0008: pgvector, rag_document, doc_chunk, strategy_metrics, rag_query, user.role
```

The migration turns on the `vector` extension. The Docker image already has pgvector.
On a **local** Postgres install, install pgvector first (Mac: `brew install pgvector`), or
switch to Docker. The two DB-assignment indexes are now in migrations; if you
created them by hand already, the migration leaves them alone.

## 4. Local LLM (everyone who demos)

Install Ollama from https://ollama.com, then:

```bash
ollama pull llama3        # ~4.7 GB, one time
ollama serve              # the desktop app already does this
```

If Ollama isn't running, the app still works and shows the most relevant filing
passages instead of a written answer.

## 5. Give yourself access

```bash
python manage.py set_role you@example.com admin      # or premium
python manage.py set_role --all-seeded premium       # seed_user_* accounts
```

Log out and back in so the frontend picks up the new role. New sign-ups are
**retail**, which cannot use ML Strategies or RAG (this is the proposal's permission model).

## 6. Load documents (one person, or each of us)

```bash
# 10-K + latest 10-Q for the stocks we demo (usually under a minute per ticker)
python manage.py ingest_filings --symbols AAPL NVDA PLTR TSLA ENPH FSLR

# every ticker in price_bar (ETFs are skipped: they don't file 10-Ks)
python manage.py ingest_filings --universe

# index methodology PDFs and announcements (download from S&P DJI / Nasdaq sites)
python manage.py ingest_documents docs/methodology/ --doc-type methodology
python manage.py ingest_documents docs/pltr_sp500_announcement.pdf --symbol PLTR --doc-type announcement
```

By default only Business, Risk Factors, MD&A, Market for Equity and Market Risk
sections are kept, capped at 150 chunks per filing. Use `--all-sections` for whole
filings. Downloads are cached in `trading_app/data/sec_cache/` (git-ignored).
Admins can also ingest from the Filing Research page.

Test from the terminal:

```bash
python manage.py rag_ask "What supply chain risks does Apple describe?" --symbol AAPL
python manage.py rag_ask "export controls" --symbol NVDA --no-llm    # retrieval only
```

## 7. Signals loop

Index additions and removals come from `trading_app/data/index_events.csv`. Add a
row for each real announcement you want to track, taken from the S&P DJI or Nasdaq press release:

```
symbol,index_name,event_type,announcement_date,effective_date,source_url
XYZ,S&P 500,ADD,2026-12-05,2026-12-22,https://...
```

```bash
python manage.py run_market_loop --once          # one pass
python manage.py run_market_loop --interval 300  # every 5 minutes, leave running in a terminal
```

Each pass refreshes prices from yfinance, creates index signals for every user,
adds volume-spike (≥2× 20-day average) and pivot-breakout signals for holders, and
logs every strategy result to `strategy_metrics`. Duplicate signals within 24 hours are skipped.

## API

| Method | Path | Who | Body / query |
| --- | --- | --- | --- |
| POST | `/api/rag/ask/` | premium | `{question, symbol?, signal_id?, k?}` |
| POST | `/api/rag/signal-brief/<signal_id>/` | premium | `{question?, effective_date?}` |
| GET | `/api/rag/documents/` | premium | `?symbol=AAPL` |
| GET | `/api/rag/history/` | premium | |
| GET | `/api/rag/status/` | any user | |
| POST | `/api/rag/ingest/` | admin | `{symbols:[...], forms?, per_form?}` |
| GET | `/api/strategy-metrics/` | premium | `?symbol=AAPL` |
| POST | `/api/ml/*` | premium (was open) | unchanged |

Answers contain `answer`, `sources` (`ref`, `section`, `filed_date`, `url`,
`similarity`, `excerpt`), `strategies` (pivot, next_day, screener, index_event, volume)
and `llm_used`.

## Where the code is

| Path | What |
| --- | --- |
| `trading_app/models.py` | `User.role`, `Document`, `DocChunk` (VectorField 384 + HNSW cosine index), `StrategyMetrics`, `RagQuery` |
| `trading_app/migrations/0008_*.py` | Creates the above and enables pgvector |
| `trading_app/rag/edgar.py` | SEC EDGAR client (ticker → CIK → filings), cached |
| `trading_app/rag/chunking.py` | Filing HTML / PDF → section-tagged ~180-word chunks |
| `trading_app/rag/embeddings.py` | sentence-transformers wrapper |
| `trading_app/rag/retrieval.py` | pgvector cosine search |
| `trading_app/rag/strategies.py` | Runs the 4 strategy classes on `price_bar`, logs `strategy_metrics` |
| `trading_app/rag/llm.py` | Ollama client |
| `trading_app/rag/service.py` | `ask()` and `signal_brief()`: prompt, answer, fallback, logging |
| `trading_app/rag_views.py`, `rag_urls.py` | API above |
| `trading_app/permissions.py` | `IsPremium`, `IsSystemAdmin` |
| `management/commands/` | `ingest_filings`, `ingest_documents`, `rag_ask`, `set_role`, `run_market_loop` |
| `frontend_react/src/components/AskHermesDrawer.jsx` | Side panel on Signal cards |
| `frontend_react/src/components/RagAnswer.jsx` | Answer with clickable [n] citations + strategy chips |
| `frontend_react/src/pages/Research.jsx` | Filing Research page |

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `type "vector" does not exist` / `could not open extension control file` | Postgres has no pgvector. Use the Docker container from `docker-compose.yml`. |
| `Set SEC_USER_AGENT in .env` | Add the line from step 2. |
| SEC returns HTTP 403 | Your `SEC_USER_AGENT` needs a real email address in it. |
| Answer says "Ollama is not reachable" | Start the Ollama app or run `ollama serve`. |
| `Ollama has no model "llama3"` | `ollama pull llama3` |
| 403 "needs a Premium Quant Analyst account" | `python manage.py set_role you@x.com premium`, then log in again. |
| First question is slow | The embedding model downloads once (~90 MB), and llama3 takes 10-60 s per answer on CPU. |
| No sources returned | Nothing ingested for that ticker yet. Check the Filing Research page's document list. |
