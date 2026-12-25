# SECURITY.md — Bharat Terminal

## 1. Password Security
- **Algorithm:** **Argon2id** (memory-hard, GPU/ASIC-resistant) via `argon2-cffi` / `passlib[argon2]`.
- **Salting:** Automatic unique cryptographic salt per password.
- **Storage & Exposure:** Only the Argon2id hash is stored in `users.password_hash`. Plaintext passwords and hashes are never logged or returned in any API response.
- **Minimum Policy:** Enforce minimum password length (e.g., 8+ characters) in Pydantic request schemas.

---

## 2. JWT Handling
- **Signing:** `HS256` with a high-entropy `JWT_SECRET_KEY` loaded from environment variables (never hardcoded in production).
- **Secret policy:** For every non-development environment, `JWT_SECRET_KEY` must be at least 32 characters and must not be a known development, placeholder, or weak value. Generate it with a cryptographically secure random generator, for example `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Length alone does not prove entropy.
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

Only exact validated origins receive CORS permission. Credentialed CORS remains disabled. CORS controls browser access to responses and does not replace bearer authentication.

## Deployment checklist

**M11 remains outstanding.** The browser stores access JWTs in localStorage. Logout clears local state only. Tokens remain valid until expiry while the account is active. There is no refresh or per-session revocation. These limitations prevent a production-readiness claim.

1. Supply environment variables through the deployment platform. Set `ENVIRONMENT=production`, `JWT_ALGORITHM=HS256`, `SQL_ECHO=false`, an explicit persistent `DATABASE_URL` and `ALLOWED_ORIGINS=https://terminal.example.org,https://admin.example.org:8443`. Set the frontend build variable `VITE_API_BASE_URL` to the public HTTPS API origin. Keep database credentials and signing material out of frontend builds, logs and source control.
2. Generate `JWT_SECRET_KEY` with a cryptographic generator such as Python's `secrets.token_urlsafe(32)` in a trusted environment. Store it directly in a secret manager and provision the same key to all instances. Use separate keys per environment. Coordinated key replacement invalidates existing JWTs. Accepted length is 32 to 4096 characters, subject to the existing weak-secret checks.
3. Only `development`, `dev`, `testing` and `test` permit HTTP origins, default to `http://localhost:5173` when origins are omitted, and expose Swagger UI, ReDoc and OpenAPI. Production, staging and custom environments require explicit HTTPS origins. Use comma-separated ASCII hostnames (IDNs in ASCII form), IPv4 or bracketed IPv6 with optional ports. Spaces around entries are ignored. Scheme and host are lowercased, default ports removed, IPv6 normalized and duplicates collapsed in first-seen order. Omit trailing slashes. Empty entries, wildcards, null, credentials, paths, queries, fragments and malformed ports fail startup.
4. Terminate TLS at a reverse proxy. Redirect HTTP to HTTPS, restrict direct backend access, preserve the Origin and Authorization headers, and trust forwarded headers only from that proxy. Keep credentials out of URLs. Disable request body and authorization logging. Validation responses expose only approved field names and fixed messages.
5. From `backend/` with the virtual environment active, confirm the intended database target privately and back it up. Run `alembic current`, then `alembic upgrade head` once, and compare `alembic current` with `alembic heads` before starting workers. Use the same configuration for Alembic and the API. Missing environment, invalid signing configuration or invalid origin settings stop initialization. Correct configuration before retrying. Never switch to development to bypass a failed deployment.
6. Start the API behind the proxy (for example, `uvicorn app.main:app --host 127.0.0.1 --port 8000` on the proxy host). Verify `GET /api/health` returns 200, anonymous `GET /api/auth/me` returns 401, and `/docs`, `/redoc` and `/openapi.json` return 404. Check an OPTIONS preflight with a trusted origin and GET method returns that origin without credential permission. An unlisted origin must receive no allow-origin header. Check login and authenticated profile retrieval using a designated test account without logging tokens.
7. SQLite permits one writer at a time. Keep its files on durable storage and avoid multi-instance writes. Rate limits are process-local, reset on restart and do not aggregate across workers. Account for this when selecting worker count and proxy limits.

---

## 5. Rate Limiting
- **Prototype:** Apply lightweight per-IP rate limiting (e.g., `slowapi` or an in-memory sliding-window middleware) on sensitive endpoints—especially `/api/auth/login`, `/api/auth/register`, and `/api/assistant/*`—to mitigate brute-force and abuse.
- **Production:** Replace in-memory counters with a shared **Redis** store behind a reverse proxy/WAF.

---

## 6. Environment Variables & Secrets Management
- All secrets (`JWT_SECRET_KEY`, `DATABASE_URL`, future `OMNIROUTE_API_KEY`) must be loaded via environment variables / `pydantic-settings`.
- `ENVIRONMENT` must be explicitly configured and non-empty; it is normalized by trimming and lowercasing. Missing or blank values fail startup validation.
- Only explicitly configured `development`, `dev`, `test`, and `testing` environments may use the development-only JWT fallback when no usable secret is provided. Every other environment, including custom names, must provide a strong `JWT_SECRET_KEY` of at least 32 characters; production keys must be generated with a cryptographically secure random generator (recommended: Python's `secrets.token_urlsafe(32)`).
- `.env` is strictly excluded via `.gitignore` and **never** committed to Git.
- `.env.example` is a local development template containing placeholders only and must never be used as production configuration.
- Application startup fails fast if required secrets are missing, weak, placeholder, or invalid in non-dev environments.
- Secret values are stored as `SecretStr` and redacted from settings representations and validation errors.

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
