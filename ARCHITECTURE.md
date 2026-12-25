# Bharat Terminal architecture

## Client

React, TypeScript, Vite and React Router render a public landing page, public-only login and registration, and a protected terminal shell. Dashboard, Screener, Company Research, Watchlists, News and AI Assistant load on demand. Dashboard and Company share a TradingView Lightweight Charts chunk. All chart inputs are simulated.

AuthProvider gates protected routes during restoration. Axios keeps access credentials in memory. One in-flight refresh serves concurrent failures within a tab. Web Locks serialize cookie changes across tabs of the same frontend origin. BroadcastChannel sends session change notices without bearer or refresh credentials. A session ID header prevents stale tabs from rotating or revoking a replacement account. A generation check discards late results. Read requests and explicit pre-handler bearer challenges permit one retry. Login, refresh, transport failures and ambiguous writes have no automatic replay.

## FastAPI contract

All paths below use the `/api` prefix. Health and registration are public. Login uses credentials. Refresh and both logout endpoints use the session cookie and CSRF checks. Other routes require a session-bound bearer JWT.

| Resource | Methods and paths |
| --- | --- |
| Health | GET /health |
| Authentication | POST /auth/register, /auth/login, /auth/refresh, /auth/logout, /auth/logout-all and GET /auth/me |
| Market | GET /market/dashboard, /market/indices/{symbol}/history |
| Research | GET /screener, /companies/{symbol}, /companies/{symbol}/history |
| Watchlists | GET and POST /watchlists, PATCH and DELETE /watchlists/{id} |
| Items | GET and POST /watchlists/{id}/items, DELETE /watchlists/{id}/items/{item_id} |
| Alert rules | GET and POST /alerts, PATCH and DELETE /alerts/{id} |
| News | GET /news and /news/{id} |
| Assistant | GET and POST /assistant/conversations, GET, PATCH and DELETE /assistant/conversations/{id}, POST /assistant/chat |

Login and refresh return access_token, token_type, expires_in, session_id and user. Only Set-Cookie transports the refresh credential. Successful logout returns 204. Invalid credentials return 401 and failed request verification returns 403. See [security](SECURITY.md) for browser headers and deployment boundaries.

## Persistence

SQLAlchemy uses file-backed SQLite with foreign keys, WAL and a busy timeout. Alembic revisions run from f0068ec6defb through 5065da1bdbf8 to 8c4f2a91d7e3. Apply migrations before serving traffic.

- users, auth_sessions and auth_refresh_tokens store accounts, session expiry and revocation, and refresh digest history.
- companies, price_history, market_indices, index_history and news_filings contain simulated research data.
- watchlists, watchlist_items and price_alerts hold user-owned lists and configured rules.
- ai_conversations and ai_messages hold user-scoped research history. The backend Gemini adapter handles generation using the existing grounding and provider error handling.

Login composes rehash and session creation in the request transaction. Standalone session operations use a separate engine-bound session. Rotation conditionally consumes a credential, checks account activity and session deadlines, extends idle expiry up to the absolute limit and inserts the replacement in one transaction. A partial unique index limits unconsumed, unrevoked credentials to one per session. Replay revocation commits before rejection. Cleanup is a bounded service operation without an automatic scheduler.
