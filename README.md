# Bharat Terminal

Phase 4.5 research prototype for Indian equities. The React terminal uses simulated market data. It provides no trading, order routing, automated alerts or live market feed. It is not production ready.

## Local setup

Use Python 3.12 and Node 22.12+ with npm. From the repository root, create a private configuration from `.env.example` only on a new installation. Preserve existing settings on upgrades. FastAPI reads process variables and local dotenv files from the backend or its parent directory. Set `ENVIRONMENT=development`, `ALLOWED_ORIGINS=http://localhost:5173` and `SESSION_COOKIE_SECURE=false` for local HTTP. Use localhost consistently across both ports. The development signing fallback is public and only suitable for isolated local work.

From `backend/` in PowerShell, confirm your database target and back up any existing database before upgrading.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
alembic current
alembic upgrade head
alembic current
python -m app.db.seed
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The default `DATABASE_URL` uses SQLite in the backend directory. Head `8c4f2a91d7e3` adds the two session tables. Skip seeding if you do not want demonstration records.

The seed loads 20 simulated Indian companies across 10 sectors and both
exchanges (16 NSE, 4 BSE), 120 trading days of simulated OHLCV history per
company, 18 simulated news/filing/macro records, and 4 simulated market
indices (NIFTY 50, SENSEX, NIFTY BANK, INDIA VIX) with 120 simulated history
points each. All market, price, index and news records are flagged
`is_simulated = true`, and every seed run prints a SIMULATED-data notice.
Re-running inserts nothing new and only backfills missing rows.

From `frontend/` run `npm ci` and `npm run dev`. Open http://localhost:5173, register and log in. Vite defaults to http://localhost:8000 for the API. Set `VITE_API_BASE_URL` in the frontend process before starting or building to override it. Use a modern browser with Web Locks on localhost or HTTPS. Serve SPA routes with an index fallback.

## Upgrading authentication

Sign in once after upgrading. Older JWTs lack a session ID and the client removes the old localStorage entry. Set `ACCESS_TOKEN_EXPIRE_MINUTES=15` explicitly if an existing configuration overrides the default. Session defaults are `SESSION_IDLE_TIMEOUT_MINUTES=1440` and `SESSION_ABSOLUTE_LIFETIME_MINUTES=10080`. The idle timeout cannot exceed the absolute lifetime.

Only backend chat generation needs `GEMINI_API_KEY`. Configure `GEMINI_MODEL`, `GEMINI_TIMEOUT_SECONDS` and `GEMINI_MAX_OUTPUT_TOKENS` as needed. Conversation management works without provider calls. Never put provider or signing credentials in Vite variables.

## Verification

Run `python -m pytest -q` from the activated backend environment. Tests use isolated settings and temporary SQLite files, with provider calls mocked. In frontend run `npm test`, `npx tsc -b`, `npm run lint` and `npm run build`.

See [architecture and API](ARCHITECTURE.md), [security and deployment limits](SECURITY.md) and [workflows and deferred work](PROJECT_CONTEXT.md).
