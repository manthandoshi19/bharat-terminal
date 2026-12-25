# Bharat Terminal

Indian financial research and analytics terminal prototype built for presentation at Vibrant Gujarat, Ahmedabad.

> **Note:** This is a **simulated-data prototype**, not a live trading or brokerage platform. All market, price, index, and news data is **SIMULATED** and labelled as such.

**Current status — Phase 3 — Backend APIs and Authentication:** Phase 1 project foundation, Phase 2 database foundation (11 SQLAlchemy models, Alembic migrations, idempotent simulated-data seed), and Phase 3 backend APIs and authentication are complete (161 backend tests passing). The AI Research Assistant API and the seven terminal frontend pages are not yet implemented.

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS v4, React Router, Axios, TradingView Lightweight Charts
- **Backend:** Python, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy, Alembic, Argon2id (`argon2-cffi`), PyJWT

## Project Structure

```text
frontend/
  src/
    components/   # reusable UI primitives (SimulatedDataBadge)
    layouts/      # terminal shell (future phase)
    pages/        # route pages (LandingPage)
    services/     # Axios instance and typed API calls
    hooks/        # custom hooks (future phase)
    types/        # shared TypeScript API types
    assets/       # static assets
  index.html
  vite.config.ts

backend/
  alembic/
    versions/     # database migration scripts
    env.py        # Alembic config wired to app settings + model metadata
  alembic.ini
  app/
    api/          # health router, auth dependency (deps.py), and routes/
                  # (auth, market, screener, companies, watchlists, alerts, news)
    core/         # config, Argon2id/JWT security, in-memory rate limiter
    models/       # SQLAlchemy 2.x ORM models (11 tables, incl. market indices)
    schemas/      # Pydantic request/response schemas (health, auth, market,
                  # company, watchlist, alert, news)
    services/     # auth, market, company, watchlist, alert, and news services
    db/           # types, engine/session (WAL + FK pragma), Base/naming
                  # conventions, seed script, owner-scoped queries, allowlists
    main.py       # FastAPI application entrypoint
  tests/          # pytest API, database, model, seed and security tests
  requirements.txt
  pytest.ini

.env.example
.gitignore
```

## Prerequisites

- Node.js 20.19+ (or 22.12+) and npm
- Python 3.11+ (tested with 3.12)

## Environment Configuration

Configuration is environment-based; no secrets live in source code.

```powershell
# From the project root
Copy-Item .env.example .env
```

- **Environment:** `ENVIRONMENT` must be explicitly configured and non-empty. It is trimmed and lowercased at startup; missing or blank values fail validation.
- **Development:** `ENVIRONMENT=development` (or `dev`, `test`, `testing`) may leave `JWT_SECRET_KEY` blank and use a known development-only fallback. `.env.example` is a local development template and is **not** a production configuration.
- **Non-development environments:** every other `ENVIRONMENT` value, including custom names, must provide `JWT_SECRET_KEY` with at least 32 characters, no known placeholder/weak value, and a key generated with a cryptographically secure random generator, for example:
  ```powershell
  python -c "import secrets; print(secrets.token_urlsafe(32))"
  ```
  Length alone does not prove entropy; always generate the secret randomly.
- **Backend:** reads `backend/.env` first, then the project-root `.env` (when started from `backend/`). `DATABASE_URL` defaults to `sqlite:///./bharat_terminal.db` (resolved relative to `backend/`).
- **Frontend:** optionally reads `frontend/.env` for `VITE_API_BASE_URL`; defaults to `http://localhost:8000`.
- `.env` is git-ignored and must never be committed. `.env.example` contains placeholders only.

## Getting Started

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Opens at `http://localhost:5173`. Other scripts: `npm run build`, `npm run lint`, `npm run preview`.

### Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Runs at `http://localhost:8000` (interactive docs at `http://localhost:8000/docs`).

### Database Setup (Phase 2 — Database Foundation)

Run these from `backend/` with the virtual environment active (the database
URL comes from `DATABASE_URL`; see `.env.example`):

```powershell
# 1. Create/upgrade the SQLite schema (creates backend\bharat_terminal.db)
alembic upgrade head

# 2. Load SIMULATED demo data (idempotent; safe to run repeatedly)
python -m app.db.seed
```

The seed loads 20 simulated Indian companies across 10 sectors and both
exchanges (16 NSE, 4 BSE), 120 trading days of simulated OHLCV history per
company, 18 simulated news/filing/macro records, and 4 simulated market
indices (NIFTY 50, SENSEX, NIFTY BANK, INDIA VIX) with 120 simulated history
points each. All market, price, index and news records are flagged
`is_simulated = true`, and every seed run prints a SIMULATED-data notice.
Re-running inserts nothing new and only backfills missing rows.

### Tests

Run the backend test suite from `backend/` with the virtual environment active:

```powershell
pytest
```

The Phase 3 backend suite covers 161 tests using throwaway SQLite databases
under pytest's temporary directory and does not touch `bharat_terminal.db`.

Both services are independently runnable; start the backend as well if you want the landing page's backend status indicator to show `ONLINE`.

## Authentication Flow

- **Registration & Login:** `POST /api/auth/register` normalizes emails, hashes passwords with **Argon2id** (`argon2-cffi`), and stores the user. `POST /api/auth/login` verifies credentials and returns an **HS256 JWT** access token.
- **Protected Routes:** Protected endpoints require `Authorization: Bearer <token>`. FastAPI's `get_current_user` dependency validates the JWT and loads the active user; `GET /api/health` is public.
- **Rate Limiting:** The prototype protects authentication endpoints with a single-process in-memory rate limiter.

## API

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/health` | Public | Liveness check (`{"status": "ok", "application": "Bharat Terminal"}`) |
| `POST` | `/api/auth/register` | Public | Register a new user (Argon2id password hash) |
| `POST` | `/api/auth/login` | Public | Authenticate user and issue HS256 JWT access token |
| `GET` | `/api/auth/me` | Bearer JWT | Return current authenticated user profile |
| `GET` | `/api/market/dashboard` | Bearer JWT | Simulated indices, sector overview, and top gainers/losers |
| `GET` | `/api/market/indices/{symbol}/history` | Bearer JWT | Simulated index OHLC history (`days` 1–365) |
| `GET` | `/api/screener` | Bearer JWT | Filter, sort, and paginate simulated companies |
| `GET` | `/api/companies/{symbol}` | Bearer JWT | Simulated company profile (optional `exchange` query param) |
| `GET` | `/api/companies/{symbol}/history` | Bearer JWT | Simulated company OHLCV price history (`days` 1–365) |
| `GET` / `POST` | `/api/watchlists` | Bearer JWT | List or create user-owned watchlists |
| `PATCH` / `DELETE` | `/api/watchlists/{watchlist_id}` | Bearer JWT | Rename or delete a user-owned watchlist |
| `GET` / `POST` | `/api/watchlists/{watchlist_id}/items` | Bearer JWT | List or add companies in a user-owned watchlist |
| `DELETE` | `/api/watchlists/{watchlist_id}/items/{item_id}` | Bearer JWT | Remove a company from a user-owned watchlist |
| `GET` / `POST` | `/api/alerts` | Bearer JWT | List or create user-owned price alerts |
| `PATCH` / `DELETE` | `/api/alerts/{alert_id}` | Bearer JWT | Update or delete a user-owned price alert |
| `GET` | `/api/news` | Bearer JWT | Filter, search, sort, and paginate simulated news & filings |
| `GET` | `/api/news/{news_id}` | Bearer JWT | Retrieve a single simulated news/filing record |

**CORS:** The localhost default applies only in development and testing. All other environments require explicit HTTPS origins. See the [deployment checklist](SECURITY.md#deployment-checklist) before running migrations or starting the API.

## Database Schema (SQLite via SQLAlchemy 2.x + Alembic)

| Table | Key relationships / constraints |
|-------|--------------------------------|
| `users` | unique `email` (normalized lowercase); non-null `password_hash`; parent of watchlists, price alerts, AI conversations |
| `companies` | unique (`symbol`, `exchange`); simulated equity master, key ratios, 52-week high/low |
| `price_history` | `company_id` → `companies.id` (CASCADE); unique (`company_id`, `trade_date`); OHLC/volume checks |
| `watchlists` | `user_id` → `users.id` (CASCADE); unique (`user_id`, `name`) |
| `watchlist_items` | `watchlist_id` → `watchlists.id`, `company_id` → `companies.id` (CASCADE); unique (`watchlist_id`, `company_id`) |
| `price_alerts` | `user_id`, `company_id` FKs (CASCADE); `condition` in `ABOVE`/`BELOW`; `is_active`, `triggered_at` |
| `news_filings` | optional `company_id` → `companies.id` (SET NULL); `category` in `NEWS`/`FILING`/`MACRO` |
| `ai_conversations` | `user_id` → `users.id` (CASCADE) |
| `ai_messages` | `conversation_id` → `ai_conversations.id` (CASCADE); `role` in `user`/`assistant` |
| `market_indices` | unique `symbol` and `name`; supports NIFTY 50, SENSEX, NIFTY BANK, INDIA VIX; simulated flag |
| `index_history` | `index_id` → `market_indices.id` (CASCADE); unique (`index_id`, `trade_date`); OHLC checks |

All tables use consistent SQLAlchemy metadata naming conventions. Mutable
records carry UTC `created_at` / `updated_at` timestamps via a custom SQLite
`UTCDateTime` type that re-attaches UTC on read; money/ratio columns use
`Numeric` with fixed precision and volume uses `BigInteger`. SQLite
`PRAGMA foreign_keys=ON` and a busy timeout are enabled on every connection;
WAL journal mode is configured when the engine is initialized, and
`pool_pre_ping` is enabled.

### Database Security Measures

- Emails are stripped and lowercased before storage/lookup (`normalize_email`
  / ORM validator). `password_hash` is required and is never included in
  model `repr` output or API responses.
- Authentication endpoints are implemented with Argon2id password hashing,
  HS256 JWTs, and `get_current_user` validation.
- Child-table access helpers in `app.db.ownership` scope watchlists, items,
  alerts, conversations and messages through their owning user.
- Dynamic filter/sort inputs are restricted to explicit ORM column
  allowlists in `app.db.allowlists`; unknown columns or directions raise
  `ValueError`.
- Deletion rules are explicit (user-owned records and history rows CASCADE,
  `news_filings.company_id` SET NULL) and enforced at the database level.
- No SQLite database files live in or are configured under `frontend/`.

## Not Yet Implemented

- Frontend terminal pages and full UI (seven core pages)
- AI Research Assistant API and integration (future OmniRoute)
- Automated price-alert evaluation and notification delivery
- Production hardening such as shared rate limiting, token revocation/refresh, and deployment security
