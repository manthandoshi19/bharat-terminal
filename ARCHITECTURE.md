# ARCHITECTURE.md — Bharat Terminal

## 1. Architectural Principles
- **Modular Monolith:** Clean separation between React SPA (`frontend/`) and FastAPI REST API (`backend/`) with zero unnecessary microservices or message brokers for a one-day prototype.
- **Independently Runnable:** Frontend (`Vite`) and Backend (`Uvicorn`) run as separate processes configured via environment variables.
- **Migration-Ready:** SQLAlchemy ORM + Alembic migrations + Pydantic schemas allow a smooth transition from SQLite to PostgreSQL without rewriting business logic.
- **AI Boundary Isolation:** Future **OmniRoute** LLM calls are encapsulated inside a backend service (`backend/app/services/`) so API keys never reach the browser.

---

## 2. Frontend Architecture
- **Stack:** React, TypeScript, Vite, Tailwind CSS, React Router, Axios, TradingView Lightweight Charts.
- **Directory Structure:**
  ```text
  frontend/
    src/
      components/   # Reusable institutional UI primitives (tables, cards, charts, badges)
      layouts/      # TerminalShell (persistent sidebar + top bar + simulated data banner)
      pages/        # 7 route pages (Login, Dashboard, Screener, Company, Watchlist, News, Assistant)
      services/     # Axios instance, auth interceptors, typed API client modules
      hooks/        # Custom React hooks (useAuth, useDebounce, useKeyboardNav)
      types/        # Shared TypeScript interfaces matching backend Pydantic schemas
      assets/       # Static icons/styles
  ```
- **State & Routing:**
  - `React Router` manages the 7 module routes plus a protected-route wrapper for authenticated views.
  - `Axios` centralizes `VITE_API_BASE_URL`, attaches `Authorization: Bearer <token>`, and handles `401` redirects to `/login`.
  - `TradingView Lightweight Charts` is wrapped in a dedicated React component that handles resize observers and dark-theme styling cleanly.

---

## 3. Backend Architecture
- **Stack:** Python, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy ORM, Alembic, Argon2 (`argon2-cffi` / `passlib`), PyJWT / `python-jose`.
- **Directory Structure:**
  ```text
  backend/
    app/
      api/          # FastAPI routers (health, auth, market, screener, companies, watchlist, news, assistant)
      core/         # Config (pydantic-settings), security (Argon2id + JWT), rate limiting
      models/       # SQLAlchemy ORM models
      schemas/      # Pydantic request/response schemas
      services/     # Business logic & future OmniRoute AI adapter
      db/           # Engine, SessionLocal, Base, seed utilities
    tests/          # Pytest API & unit tests
  ```
- **Layering Rule:** `api/` handles HTTP & dependency injection -> `services/` holds business logic -> `models/` & `db/` handle persistence. No raw SQL in routers.

---

## 4. Database Design Proposal (SQLite Initially)
All tables use integer or UUID primary keys, explicit foreign keys, and UTC timestamps (`created_at`, `updated_at`).

| Entity / Table | Key Columns | Purpose |
|----------------|-------------|---------|
| `users` | `id`, `email` (unique), `full_name`, `password_hash`, `is_active`, `created_at` | User accounts with Argon2id hashes |
| `companies` | `id`, `symbol` (unique), `name`, `exchange` (NSE/BSE), `sector`, `industry`, `market_cap_cr`, `pe_ratio`, `pb_ratio`, `roe_pct`, `dividend_yield_pct`, `last_price`, `change_pct`, `is_simulated` | Simulated Indian equity master & key ratios |
| `price_history` | `id`, `company_id` (FK), `trade_date`, `open`, `high`, `low`, `close`, `volume` | Daily OHLCV series for Lightweight Charts |
| `watchlists` | `id`, `user_id` (FK), `name`, `created_at` | Named watchlists per user |
| `watchlist_items` | `id`, `watchlist_id` (FK), `company_id` (FK), `added_at` | Join table linking watchlists and companies |
| `price_alerts` | `id`, `user_id` (FK), `company_id` (FK), `condition` (`ABOVE`/`BELOW`), `target_price`, `is_triggered`, `created_at` | User-configured price alert rules |
| `news_filings` | `id`, `company_id` (FK, nullable), `title`, `category` (`NEWS`/`FILING`/`MACRO`), `source`, `summary`, `published_at`, `is_simulated` | Simulated news & exchange announcements |
| `ai_conversations` | `id`, `user_id` (FK), `title`, `created_at` | Per-user AI assistant threads |
| `ai_messages` | `id`, `conversation_id` (FK), `role` (`user`/`assistant`), `content`, `created_at` | Persisted chat messages |

---

## 5. API Communication
- **Protocol:** JSON over HTTP/HTTPS under `/api/*`.
- **Health Check:** `GET /api/health` -> `{"status": "ok", "application": "Bharat Terminal"}`.
- **Simulated Data Marking:** Market/company/news payloads include `"is_simulated": true` or a consistent metadata flag so the UI can always surface the simulated-data indicator.
- **Error Format:** Standard FastAPI `HTTPException` JSON (`{"detail": "..."}`) with appropriate HTTP status codes (`400`, `401`, `403`, `404`, `422`, `429`).

---

## 6. Authentication Flow
1. **Register (`POST /api/auth/register`):** Validates email & password policy via Pydantic, hashes password with **Argon2id**, stores user in `users`.
2. **Login (`POST /api/auth/login`):** Verifies password against Argon2id hash, issues a signed **JWT** access token (`sub: user_id`, `exp`, `iat`).
3. **Authenticated Requests:** Frontend sends `Authorization: Bearer <token>`. FastAPI `get_current_user` dependency decodes/verifies the JWT and loads the active user.
4. **Session Check (`GET /api/auth/me`):** Returns current user profile (excluding `password_hash`).

---

## 7. Future Production Migration Strategy
1. **Database:** Switch `DATABASE_URL` from SQLite to **PostgreSQL** (and **TimescaleDB** for tick/OHLCV time-series) using existing SQLAlchemy models and Alembic migrations.
2. **Market Data:** Replace seeded simulated tables with licensed NSE/BSE/vendor feed adapters behind the existing `services/` interface, plus Redis caching for hot quotes.
3. **AI Integration:** Plug **OmniRoute** API credentials into `backend/app/services/ai_service.py` with streaming SSE responses, prompt guardrails, and citation grounding against internal filings.
4. **Auth & Security:** Move JWTs to `HttpOnly; Secure; SameSite=Lax` cookies, add refresh token rotation, RBAC, and centralized audit logging.
5. **Deployment:** Containerize `frontend` (Nginx static build) and `backend` (Gunicorn + Uvicorn workers) behind a TLS reverse proxy with structured logging and OpenTelemetry metrics.
