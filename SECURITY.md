# SECURITY.md — Bharat Terminal

## 1. Password Security
- **Algorithm:** **Argon2id** (memory-hard, GPU/ASIC-resistant) via `argon2-cffi` / `passlib[argon2]`.
- **Salting:** Automatic unique cryptographic salt per password.
- **Storage & Exposure:** Only the Argon2id hash is stored in `users.password_hash`. Plaintext passwords and hashes are never logged or returned in any API response.
- **Minimum Policy:** Enforce minimum password length (e.g., 8+ characters) in Pydantic request schemas.

---

## 2. JWT Handling
- **Signing:** `HS256` with a high-entropy `JWT_SECRET_KEY` loaded from environment variables (never hardcoded).
- **Claims:** Include `sub` (user ID), `iat` (issued at), and `exp` (expiration, e.g., 60 minutes for prototype).
- **Validation:** Every protected route verifies signature, algorithm whitelist (`["HS256"]`), and expiration via FastAPI `Depends(get_current_user)`.
- **Revocation Note:** Stateless JWTs cannot be individually revoked without a token blocklist; keep `exp` short.

---

## 3. API Validation
- **Strict Schemas:** All request bodies, path params, and query params are validated using **Pydantic v2** models (type checks, string length bounds, numeric ranges, enum constraints).
- **Response Filtering:** Use explicit `response_model` schemas on FastAPI routes to prevent accidental over-exposure of internal ORM fields.
- **Payload Limits:** Rely on Uvicorn/reverse-proxy request size limits to prevent oversized JSON payloads.

---

## 4. CORS (Cross-Origin Resource Sharing)
- Configure FastAPI `CORSMiddleware` with an explicit `ALLOWED_ORIGINS` list from environment variables (e.g., `http://localhost:5173` during local Vite development).
- **Rule:** Never combine `allow_origins=["*"]` with `allow_credentials=True`. Restrict `allow_methods` and `allow_headers` to what the frontend actually uses.

---

## 5. Rate Limiting
- **Prototype:** Apply lightweight per-IP rate limiting (e.g., `slowapi` or an in-memory sliding-window middleware) on sensitive endpoints—especially `/api/auth/login`, `/api/auth/register`, and `/api/assistant/*`—to mitigate brute-force and abuse.
- **Production:** Replace in-memory counters with a shared **Redis** store behind a reverse proxy/WAF.

---

## 6. Environment Variables & Secrets Management
- All secrets (`JWT_SECRET_KEY`, `DATABASE_URL`, future `OMNIROUTE_API_KEY`) must be loaded via environment variables / `pydantic-settings`.
- `.env` is strictly excluded via `.gitignore` and **never** committed to Git.
- `.env.example` provides safe placeholder keys and documentation only.
- Application startup fails fast if required secrets are missing in non-dev environments.

---

## 7. SQL Injection Prevention
- **ORM Only:** All database reads and writes use **SQLAlchemy ORM** parameterized queries.
- **Prohibited:** String formatting, f-strings, or `+` concatenation inside raw SQL queries (`text(...)` without bound parameters) is strictly forbidden.
- **Dynamic Sorting/Filtering:** Screener sort columns and directions must be validated against an explicit allowlist/Enum before mapping to SQLAlchemy column attributes.

---

## 8. Authentication and Authorization
- **Authentication:** Required for Watchlists, Price Alerts, and AI Research Assistant endpoints.
- **Authorization (IDOR Prevention):** Every query for `watchlists`, `watchlist_items`, `price_alerts`, and `ai_conversations` must filter by `user_id == current_user.id` so users cannot read or modify another user's resources.

---

## 9. Security Limitations of This Prototype
Because this is a one-day demonstration prototype for Vibrant Gujarat:
1. **Local Transport:** Local development runs over `http://localhost`; production **must** terminate TLS (`HTTPS`) at a reverse proxy.
2. **Token Storage:** Storing JWT in browser `localStorage` is acceptable for a one-day demo but vulnerable to XSS; production should use `HttpOnly; Secure; SameSite=Lax` cookies with CSRF protection.
3. **Single-Process Rate Limiting:** In-memory rate limits reset on server restart and do not coordinate across multiple workers.
4. **No MFA / RBAC / Audit Log:** Single user role only; enterprise deployments require RBAC, MFA, and immutable security audit logs.
5. **SQLite Concurrency:** SQLite is single-writer and not suitable for multi-instance production workloads.
6. **Simulated Data:** No real PII or live financial transactions are processed in this prototype.
