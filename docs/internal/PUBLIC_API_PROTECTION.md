# Public MVP API protection

Anonymous ownership uses an HttpOnly, SameSite=Lax cookie (Secure in production).
Only its SHA-256 digest is persisted in the existing demo_sessions.owner_id column.
No migration or login screen. Historical owner_id=admin sessions cannot be safely
claimed: the browser starts a fresh session; the database rows remain untouched.
Cookie expiration is 30 days. Clearing cookies loses access to the old demo.

Caddy overwrites X-Piggy-Client-IP; only the private backend trusts it via
PIGGY_TRUST_CADDY=true. Never publish backend:8000 in production. Origin allowlist
is supplied from SITE_ADDRESS. Browser requests include cookies and bootstrap once
per session. Use the same hostname for frontend and API in production.

No chat-turn-per-minute quota: one AI turn at a time per owner, up to four active/
queued requests total; queue wait 30s. Actual provider calls (failed attempts,
retries, fallback, search included) default to 600/10min per owner, 1200/10min per IP,
2400/hour and 6000/day globally, with six outbound calls concurrently. General API
traffic is 600/minute/IP, new sessions 60/10min/IP and 2000/day globally. Limits are
configurable through .env.production.example. These are attempt caps, not dollar
budgets or a guarantee against distributed abuse. Read-only requests and ledger
operations do not consume the model budget. 429 includes Retry-After.

The counters and queue are process-local and reset on restart. Run exactly one
Uvicorn worker for this MVP. Multiple workers/instances need a shared limiter.
1 MiB raw bodies are checked before JSON/CSV parsing; Caddy also caps API uploads.
Input limits: chat 8000 characters, CSV/transaction overrides 2000 rows.

Run backend tests/test_public_security.py plus the full SQLite and PostgreSQL
suites. Frontend test:session-access checks cookie transport and legacy-session
recovery; existing retry tests check financial command idempotency.
