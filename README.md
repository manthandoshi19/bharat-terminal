# Bharat Terminal

Indian financial research and analytics terminal prototype built for presentation at Vibrant Gujarat, Ahmedabad.

> **Note:** All prototype market data is **SIMULATED**. This is a research/analytics prototype, not a production trading or brokerage platform.

**Current status — Phase 1 (Foundation):** project structure, tooling, a minimal health endpoint, and a minimal React landing page. Database models/migrations, authentication endpoints, market-data modules, and the seven terminal pages are intentionally not implemented until Phase 1 is approved.

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS v4, React Router, Axios, TradingView Lightweight Charts
- **Backend:** Python, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy, Alembic, Argon2id (`argon2-cffi`), PyJWT

## Project Structure

```text
frontend/
  src/
    components/   # reusable UI primitives (SimulatedDataBadge)
    layouts/      # terminal shell (reserved for Phase 2)
    pages/        # route pages (LandingPage)
    services/     # Axios instance and typed API calls
    hooks/        # custom hooks (reserved for Phase 2)
    types/        # shared TypeScript API types
    assets/       # static assets
  index.html
  vite.config.ts

backend/
  app/
    api/          # FastAPI routers (health)
    core/         # environment-based settings
    models/       # SQLAlchemy ORM models (reserved for Phase 2)
    schemas/      # Pydantic request/response schemas
    services/     # business logic / future OmniRoute adapter (Phase 2)
    db/           # engine, session, base (reserved for Phase 2)
    main.py       # FastAPI application entrypoint
  tests/          # pytest API tests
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

- **Backend:** reads `backend/.env` first, then the project-root `.env` (when started from `backend/`). Defaults work for local Phase 1 development.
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

Run backend tests from `backend/` with the virtual environment active:

```powershell
pytest
```

Both services are independently runnable; start the backend as well if you want the landing page's backend status indicator to show `ONLINE`.

## API

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/health` | Liveness check |

```json
GET http://localhost:8000/api/health
{
  "status": "ok",
  "application": "Bharat Terminal"
}
```

**CORS:** allowed origins come from `ALLOWED_ORIGINS` (default `http://localhost:5173`). Open the frontend at `http://localhost:5173` (not `127.0.0.1`) or add your origin to `ALLOWED_ORIGINS`.

## Not Yet Implemented (Pending Approval)

- Database schema, SQLAlchemy models, and Alembic migrations
- Registration/login endpoints (Argon2id + JWT)
- Simulated market data, screeners, watchlists, alerts, news, and AI assistant
- OmniRoute integration and the seven terminal pages
