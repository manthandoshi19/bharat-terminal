# SECURITY.md — Bharat Terminal

## 1. Password Security
- **Algorithm:** **Argon2id** (memory-hard, GPU/ASIC-resistant) via `argon2-cffi`.
- **Salting:** Automatic unique cryptographic salt per password.
- **Storage & Exposure:** Only the Argon2id hash is stored in `users.password_hash`. Plaintext passwords and hashes are never logged or returned in any API response.
- **Minimum Policy:** Enforce minimum password length (e.g., 8+ characters) in Pydantic request schemas.

---

## 2. JWT Handling
- **Signing:** `HS256` with a high-entropy `JWT_SECRET_KEY` loaded from environment variables (never hardcoded in production).
- **Secret policy:** For every non-development environment, `JWT_SECRET_KEY` must be at least 32 characters and must not be a known development, placeholder, or weak value. Generate it with a cryptographically secure random generator, for example `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Length alone does not prove entropy.
- Access JWTs contain sub, sid, iat and exp. The default lifetime is 15 minutes. Each protected request verifies HS256, expiry, active account, session ownership, revocation and both deadlines. Tokens without sid require a new login.
- The SPA holds the JWT in memory. A host-only HttpOnly cookie named bt_refresh uses SameSite=Strict, Path=/api/auth and the session idle deadline clamped to absolute expiry. Secure is forced outside development/test and enabled by default. Only disable it for isolated localhost HTTP.
- The server generates 32 random bytes per refresh credential and retains SHA-256 digests. Replaying a consumed credential revokes that session and its replacements. Logout revokes one session, logout-all revokes the authenticated account?s sessions. Signing key replacement alone does not revoke refresh credentials.
- Browser login and cookie operations require an exact allowed Origin and X-CSRF header with value 1. Login without Origin supports non-browser JSON clients. Refresh and logout always require both headers. A cross-origin form cannot supply the header. Only /api/auth/ permits credentialed CORS. Use one canonical frontend origin and a same-site HTTPS API. Different sites cannot share this Strict cookie flow.
- Keep passwords, tokens, cookies, SQL parameters and provider credentials out of logging and diagnostics. XSS can still act as the user. Use trusted frontend code and restrict deployment origins.

## Deployment checklist

1. Supply environment variables through the deployment platform. Set `ENVIRONMENT=production`, `JWT_ALGORITHM=HS256`, `SQL_ECHO=false`, an explicit persistent `DATABASE_URL` and `ALLOWED_ORIGINS=https://terminal.example.org,https://admin.example.org:8443`. Set the frontend build variable `VITE_API_BASE_URL` to the public HTTPS API origin. Keep database credentials and signing material out of frontend builds, logs and source control.
2. Generate `JWT_SECRET_KEY` with a cryptographic generator such as Python's `secrets.token_urlsafe(32)` in a trusted environment. Store it directly in a secret manager and provision the same key to all instances. Use separate keys per environment. Coordinated key replacement invalidates existing JWTs. Accepted length is 32 to 4096 characters, subject to the existing weak-secret checks.
3. Only `development`, `dev`, `testing` and `test` permit HTTP origins, default to `http://localhost:5173` when origins are omitted, and expose Swagger UI, ReDoc and OpenAPI. Production, staging and custom environments require explicit HTTPS origins. Use comma-separated ASCII hostnames (IDNs in ASCII form), IPv4 or bracketed IPv6 with optional ports. Spaces around entries are ignored. Scheme and host are lowercased, default ports removed, IPv6 normalized and duplicates collapsed in first-seen order. Omit trailing slashes. Empty entries, wildcards, null, credentials, paths, queries, fragments and malformed ports fail startup.
4. Terminate TLS at a reverse proxy. Redirect HTTP to HTTPS, restrict direct backend access, preserve the Origin and Authorization headers, and trust forwarded headers only from that proxy. Keep credentials out of URLs. Disable request body and authorization logging. Validation responses expose only approved field names and fixed messages.
5. From `backend/` with the virtual environment active, confirm the intended database target privately and back it up. Run `alembic current`, then `alembic upgrade head` once, and compare `alembic current` with `alembic heads` before starting workers. Use the same configuration for Alembic and the API. Missing environment, invalid signing configuration or invalid origin settings stop initialization. Correct configuration before retrying. Never switch to development to bypass a failed deployment.
6. Start the API behind the proxy (for example, `uvicorn app.main:app --host 127.0.0.1 --port 8000` on the proxy host). Verify `GET /api/health` returns 200, anonymous `GET /api/auth/me` returns 401, and `/docs`, `/redoc` and `/openapi.json` return 404. Check an OPTIONS preflight with a trusted origin and GET method returns that origin without credential permission. An unlisted origin must receive no allow-origin header. Check login and authenticated profile retrieval using a designated test account without logging tokens.
7. SQLite permits one writer at a time. Keep its files on durable storage and avoid multi-instance writes. Rate limits are process-local, reset on restart and do not aggregate across workers. Account for this when selecting worker count and proxy limits.

---

## Operational limits

Registration and login share a process-local sliding window by peer IP (5 requests per 60 seconds by default). Assistant chat uses user and IP (20 per 60 seconds). AUTH_RATE_LIMIT_MAX_REQUESTS, AUTH_RATE_LIMIT_WINDOW_SECONDS and corresponding ASSISTANT_RATE_LIMIT settings control the limits. Exceeded limits return 429 with Retry-After. Restarts clear counters and workers have independent budgets. Shared enforcement remains deployment work.

Owner-scoped queries protect watchlists, alerts and conversations. SQLAlchemy parameter binding, validated inputs and filtered responses limit data exposure. Keep GEMINI_API_KEY on the backend. Treat prompts as data sent to an external provider. Use synthetic accounts for demos. This SQLite prototype has no MFA, enterprise audit trail or distributed rate limiter. It is not production ready.
