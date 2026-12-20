# Hermes Trading Platform - Backend API

[![Python](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/)
[![Django](https://img.shields.io/badge/django-4.2-green.svg)](https://www.djangoproject.com/)
[![Django REST Framework](https://img.shields.io/badge/DRF-3.14-orange.svg)](https://www.django-rest-framework.org/)
[![PostgreSQL](https://img.shields.io/badge/postgres-16%20%2B%20pgvector-336791.svg)](https://github.com/pgvector/pgvector)

## 📊 Overview

Django REST API backend for the Hermes Trading Platform. It provides user management with access tiers, portfolio tracking, simulated trading, the Herm_trades bot, four rule-based ML strategies, real-time prices via Yahoo Finance, and a **RAG research assistant** that answers questions from SEC filings using a local LLM.

Everything runs on localhost. Filings are embedded on your machine and answers come from a local Ollama model, so nothing is sent to a cloud AI API.

> **📚 For full project documentation, see the [Main README](../README.md).** RAG details are in [RAG_SETUP.md](../RAG_SETUP.md).

---

## 🚀 Quick Setup

### Prerequisites
- **Python 3.11.** The pinned pandas/scikit-learn/xgboost versions don't install on 3.12+. On Mac: `brew install python@3.11`.
- **Docker Desktop** (runs PostgreSQL 16 with pgvector)
- **Ollama** from https://ollama.com (local LLM)
- **Node.js 20** for the frontend

### Installation

1. **Create and activate a virtual environment**
   ```bash
   cd backend_django
   python3.11 -m venv venv          # Windows: py -3.11 -m venv venv

   source venv/bin/activate         # macOS/Linux
   venv\Scripts\activate            # Windows
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```
   On Windows/Linux, run `pip install torch --index-url https://download.pytorch.org/whl/cpu` first for a much smaller CPU-only PyTorch.

3. **Create your `.env`**
   ```bash
   cd trading_back
   cp .env.example .env             # Windows: copy .env.example .env
   ```
   Then set your email in `SEC_USER_AGENT`, keeping the text before it:
   ```
   SEC_USER_AGENT="QuantLens student project your.email@school.edu"
   ```

4. **Start PostgreSQL**
   ```bash
   cd ..                            # back to backend_django/
   docker compose up -d
   docker ps                        # hermes_postgres should be "Up"
   ```

5. **Create the tables**
   ```bash
   cd trading_back
   python manage.py migrate
   ```

6. **Load data**
   ```bash
   python manage.py load_prices          # 5 years of daily prices, 108 tickers (a few minutes)
   python manage.py seed_trading_data    # 20 demo users with 90 days of history (~1 minute)
   ```

7. **Create your account and set roles**
   ```bash
   python manage.py createsuperuser
   python manage.py set_role you@example.com admin
   python manage.py set_role --all-seeded premium
   ```
   Demo logins: `seed_user_01@hermes.test` … `seed_user_20@hermes.test`, password `hermes123`.

8. **Download the local LLM**
   ```bash
   ollama pull llama3.2             # ~2 GB, runs well on a laptop
   ```

9. **Ingest SEC filings**
   ```bash
   python manage.py ingest_filings --symbols AAPL NVDA TSLA
   python manage.py rag_ask "What supply chain risks does Apple describe?" --symbol AAPL
   ```

10. **Start the server**
    ```bash
    python manage.py runserver
    ```

The API is at **http://127.0.0.1:8000/api/**, and the frontend (`npm start` in `frontend_react/`) at **http://localhost:3000**.

### Starting it again later

```bash
cd backend_django && source venv/bin/activate
docker compose up -d
cd trading_back && python manage.py runserver
```
Keep the Ollama app open in the background. In a second terminal: `cd frontend_react && npm start`.

---

## 🏗️ Project Structure

```
backend_django/
├── requirements.txt
├── docker-compose.yml              # PostgreSQL 16 + pgvector
├── db_assignment/                  # schema.sql, EXPLAIN ANALYZE queries + outputs
└── trading_back/
    ├── manage.py
    ├── .env.example                # copy to .env
    ├── trading_back/settings.py    # DB settings read from .env
    └── trading_app/
        ├── models.py               # all tables (see below)
        ├── views.py                # core API
        ├── serializers.py
        ├── urls.py
        ├── permissions.py          # IsPremium, IsSystemAdmin
        ├── herm_trades.py          # Herm_trades bot API
        ├── auto_trading_engine.py  # risk profiles
        ├── backtest_hermes_bot.py
        ├── ml_views.py, ml_urls.py # /api/ml/*
        ├── rag_views.py, rag_urls.py  # /api/rag/*
        ├── ml_models/
        │   ├── pivot.py
        │   ├── nextday_prediction.py
        │   ├── stock_screener.py
        │   └── index_rebalancing.py
        ├── rag/
        │   ├── edgar.py            # SEC EDGAR client (ticker → CIK → filings)
        │   ├── chunking.py         # filing HTML/PDF → section-tagged chunks
        │   ├── embeddings.py       # all-MiniLM-L6-v2 (384-dim)
        │   ├── ingest.py           # store documents + chunks
        │   ├── retrieval.py        # pgvector cosine search
        │   ├── strategies.py       # runs the 4 strategies on price_bar, logs results
        │   ├── llm.py              # Ollama client
        │   └── service.py          # ask() and signal_brief()
        ├── data/
        │   ├── prices/             # sample CSVs
        │   ├── index_events.csv    # index additions/removals for the market loop
        │   └── sec_cache/          # downloaded filings (git-ignored)
        ├── management/commands/    # see "Management Commands"
        └── migrations/
```

---

## 📚 Database Models

All tables live in PostgreSQL. `db_assignment/schema.sql` has the full DDL.

| Model (table) | Key fields | Purpose |
| --- | --- | --- |
| **User** (`trading_user`) | email (login), username, name, userid, balance, realized_profit_loss, **role** | Custom user with token auth. `role` is `retail`, `premium` or `admin` |
| **Transaction** (`trading_transaction`) | user, transaction_type, debit, credit, balance_after, description, date | Ledger of buy, sell, deposit, withdrawal, dividend and fee entries |
| **Holding** (`trading_holding`) | user, stock, quantity, buying_price, current_price | Open positions; invested value, current value and P/L are computed |
| **PortfolioSnapshot** (`portfolio_snapshot`) | user, timestamp, total_value, cash_balance, holdings_value | Powers the performance charts |
| **StockSnapshot** (`stock_snapshot`) | user, stock, timestamp, quantity, current_price, current_value | Per-stock history |
| **Signal** (`trading_signal`) | user, stock, signal_type, action, title, description, index_name, current_price, is_read, is_active | Alerts: `index_addition`, `index_removal`, `price_target`, `volume_spike` |
| **AutoTradingBot** (`auto_trading_bot`) | user, risk_level, initial/current_capital, trade counts, status, strategy toggles | Herm_trades bots |
| **PriceBar** (`price_bar`) | symbol, date, open, high, low, close, volume | Daily OHLCV; unique on (symbol, date) |
| **Document** (`rag_document`) | symbol, doc_type, title, source_url, source_id, filed_date | One SEC filing or methodology PDF |
| **DocChunk** (`doc_chunk`) | document, symbol, chunk_index, section, content, **embedding (vector 384)** | Paragraph-sized chunks with a pgvector HNSW cosine index |
| **StrategyMetrics** (`strategy_metrics`) | symbol, strategy, output_signal, confidence, target_price, risk_rating, payload | Audit trail of every strategy run |
| **RagQuery** (`rag_query`) | user, signal, symbol, question, answer, chunk_ids, model, latency_ms | Log of every RAG question |

**Indexes worth knowing:** `(user_id, timestamp DESC)` on portfolio_snapshot, a partial index on unread active signals, `price_bar(date)`, and `doc_chunk.embedding` HNSW (`vector_cosine_ops`, m=16, ef_construction=64).

---

## 👥 Roles and Access

| Role | Can do | Set with |
| --- | --- | --- |
| **retail** (default for sign-ups) | Portfolio, trading, holdings, signals, bots | — |
| **premium** | Everything above + ML Strategies + RAG (Filing Research, Ask Hermes) | `python manage.py set_role EMAIL premium` |
| **admin** | Everything + ingest filings from the UI | `python manage.py set_role EMAIL admin` |

Superusers count as admin. Users can't change their own role through the API. Log out and back in after a role change.

---

## 🔌 API Endpoints

All protected endpoints need:
```
Authorization: Token <your_token_here>
```
Base URL: `http://localhost:8000/api/`

### Users
| Method | Path | Body |
| --- | --- | --- |
| POST | `/users/register/` | `{username, email, password, password_confirm, name}` |
| POST | `/users/login/` | `{email, password}` → `{token, user}` |
| GET | `/users/profile/` | — (includes `role`) |
| PUT/PATCH | `/users/update_profile/` | `{name}` |
| POST | `/users/logout/` | — |

### Trading, Holdings, Portfolio
| Method | Path | Body / notes |
| --- | --- | --- |
| POST | `/trading/buy/` | `{stock, quantity, price}` |
| POST | `/trading/sell/` | `{stock, quantity, price}` |
| POST | `/trading/get_stock_price/` | `{stock, period?}` (1D, 1W, 1M, 3M, 1Y, 5Y) |
| GET | `/holdings/` · `/holdings/summary/` | — |
| POST | `/holdings/refresh_prices/` | — |
| GET | `/portfolio/summary/` · `/portfolio/performance/` | — |
| POST | `/portfolio-snapshots/save_snapshot/` | — |
| GET | `/portfolio-snapshots/portfolio_history/?period=1M` | 1W, 1M, 3M |
| GET | `/portfolio-snapshots/stock_history/?stock=AAPL&period=1M` | — |

### Herm_trades Bots
| Method | Path | Body |
| --- | --- | --- |
| POST | `/herm/create/` | `{investment_amount, risk_level, duration_weeks}` |
| GET | `/herm/list/` | — |
| GET | `/herm/<id>/status/` | — |

### Signals
| Method | Path |
| --- | --- |
| GET | `/signals/` · `/signals/active/` · `/signals/unread_count/` |
| POST | `/signals/<id>/mark_read/` · `/signals/<id>/dismiss/` |

### ML Strategies (premium)
| Method | Path | Body |
| --- | --- | --- |
| POST | `/ml/pivot/` | `{high, low, close}` |
| POST | `/ml/predict/` | `{stock_symbol, open_price, high, low, close, volume}` |
| POST | `/ml/screener/` | `{market_cap, volume, sector?}` |
| POST | `/ml/index-event/` | `{stock_symbol, event_type: ADD\|DELETE, announcement_date, effective_date, current_price, index_name?}` |

### RAG: Filing Research (premium unless noted)
| Method | Path | Body / query |
| --- | --- | --- |
| POST | `/rag/ask/` | `{question, symbol?, signal_id?, k?}` |
| POST | `/rag/signal-brief/<signal_id>/` | `{question?, effective_date?}`: runs all strategies + filing search and answers the core question for a Signal |
| GET | `/rag/documents/` | `?symbol=AAPL` |
| GET | `/rag/history/` | your last 30 questions |
| GET | `/rag/status/` | any user: document counts, embedding model, Ollama status |
| POST | `/rag/ingest/` | **admin**: `{symbols: [...], forms?: ["10-K","10-Q"], per_form?}` (runs in background) |
| GET | `/strategy-metrics/` | `?symbol=AAPL` |

Answer shape:
```json
{
  "answer": "Apple relies on partners in Asia for final assembly ... [1]",
  "llm_used": true,
  "model": "llama3.2",
  "latency_ms": 21000,
  "sources": [{"ref": 1, "symbol": "AAPL", "doc_type": "10-K", "filed_date": "...",
               "section": "Item 1A. Risk Factors", "similarity": 0.57, "url": "...", "excerpt": "..."}],
  "strategies": {"pivot": {...}, "next_day": {...}, "screener": {...}, "index_event": {...}, "volume": {...}}
}
```
If Ollama isn't running, `llm_used` is `false` and `answer` lists the most relevant passages instead.

---

## 🛠️ Management Commands

Run from `trading_back/` with the venv active.

| Command | What it does |
| --- | --- |
| `load_prices [--tickers ...] [--period 5y] [--from-csv]` | Daily OHLCV into `price_bar` from yfinance; skips existing rows |
| `seed_trading_data [--users 20] [--days 90] [--wipe]` | Demo users with holdings, transactions, signals, snapshots |
| `set_role EMAIL retail\|premium\|admin` · `set_role --all-seeded premium` | Change access tier |
| `ingest_filings --symbols AAPL NVDA` · `--universe` · `--forms 10-K 10-Q 8-K` · `--all-sections` | Download from SEC EDGAR, chunk, embed, store |
| `ingest_documents PATH... --doc-type methodology\|announcement [--symbol X]` | Local PDF/HTML/TXT/MD (e.g. index methodology PDFs) |
| `rag_ask "question" [--symbol AAPL] [--no-llm]` | Ask from the terminal |
| `run_market_loop --once` · `--interval 300` · `--no-fetch` | Refresh prices, emit index/volume/pivot Signals, log strategy metrics |
| `backtest_hermes [--risk-level MEDIUM] [--investment 1000]` | Backtest the bot |

**Index events:** add real additions/removals (from S&P DJI or Nasdaq press releases) to `trading_app/data/index_events.csv`:
```
symbol,index_name,event_type,announcement_date,effective_date,source_url
```

---

## 🤖 Herm_trades Risk Configuration

| | LOW | MEDIUM | HIGH |
| --- | --- | --- | --- |
| Expected monthly return | 2% | 5% | 10% |
| Stop loss | 5% | 8% | 15% |
| Take profit | 10% | 15% | 25% |
| Max position size | 20% | 30% | 40% |
| Watchlist | AAPL, MSFT, GOOGL, AMZN, TSLA, META, NVDA, JPM, V, JNJ | AAPL, MSFT, GOOGL, AMZN, TSLA, META, NVDA, AMD, NFLX, DIS | TSLA, NVDA, AMD, META, NFLX, PLTR, RIVN, LCID, SOFI, HOOD |

---

## 🔧 Configuration (`trading_back/.env`)

```env
POSTGRES_DB=hermes_trading
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_HOST=localhost
POSTGRES_PORT=5432

SEC_USER_AGENT="QuantLens student project your.email@school.edu"
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
RAG_TOP_K=6
```
`USE_SQLITE=1` switches back to the old `db.sqlite3`, which is only useful for exporting old data.

---

## 🧪 Testing

```bash
python manage.py test
```
For the database assignment queries: `psql -h localhost -p 5432 -U postgres -d hermes_trading -f ../db_assignment/explain_queries.sql`

---

## 🐛 Troubleshooting

| Problem | Fix |
| --- | --- |
| pandas/numpy fail to build during `pip install` | Your venv isn't Python 3.11. Delete `venv` and recreate it with `python3.11 -m venv venv` |
| `port 5432 ... address already in use` on `docker compose up` | Another Postgres is running. Change `docker-compose.yml` to `"5433:5432"` and set `POSTGRES_PORT=5433` in `.env` (don't commit the compose change) |
| `connection refused` | Docker Desktop isn't running, or the container is stopped: `docker compose up -d` |
| `type "vector" does not exist` | You're connected to a Postgres without pgvector. Use the Docker container |
| Ingestion fails with `dlopen ... _spropack ... __thread_bss` (macOS) | Old scipy build. `pip install "numpy==1.26.4" "scipy>=1.16"` (already in requirements.txt) |
| SEC returns HTTP 403 | `SEC_USER_AGENT` must contain a real email |
| "Ollama is not reachable" | Open the Ollama app, or run `ollama serve` |
| `Ollama has no model "llama3.2"` | `ollama pull llama3.2` |
| Answers take minutes | Use `llama3.2`, not `llama3` (8B), on laptops |
| 403 "needs a Premium Quant Analyst account" | `set_role EMAIL premium`, then log in again |
| Dashboard 1M chart empty | Seed snapshots are older than a month. Use 3M, or `seed_trading_data --wipe` |
| `HF_TOKEN` warning | Harmless; Hugging Face only rate-limits the one-time model download |

---

## 📦 Key Dependencies

Django 4.2 · DRF 3.14 · psycopg2 · **pgvector** · **sentence-transformers** (PyTorch) · requests · beautifulsoup4 · pypdf · yfinance · pandas 2.0 · numpy 1.26 · scipy ≥ 1.16 · scikit-learn 1.2 · xgboost 1.7. See `requirements.txt`.

---

## 🛠️ Admin Interface

**http://localhost:8000/admin/**, logged in as a superuser. Users (with editable role), Transactions, Holdings, Bots, Signals, Snapshots, Documents, Doc chunks, Strategy metrics and RAG queries are all there.

---

## 📚 Additional Resources

- [Main README](../README.md) · [RAG setup](../RAG_SETUP.md) · [Frontend README](../frontend_react/README.md)
- [Django](https://docs.djangoproject.com/) · [DRF](https://www.django-rest-framework.org/) · [pgvector](https://github.com/pgvector/pgvector) · [Ollama](https://ollama.com) · [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
