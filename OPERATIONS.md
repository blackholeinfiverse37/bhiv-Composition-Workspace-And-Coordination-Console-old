# Operations Runbook — BHIV Sovereign Agent Composer

**Owners:** Rhugved Chavan (Core & Telemetry Contracts), Aryan Sawant (Packaging & Ops Probes)

## 1. Health, Readiness & Metrics Endpoints
- `GET /healthz`: Process liveness probe (`{"status": "ok"}`).
- `GET /readyz`: SQLite DB readiness probe (`{"ready": true}` or `503 database_unavailable`).
- `GET /composer/health`: Core engine health + honest status of all 9 ecosystem integrations (`live_configured` vs `blocked_*`).
- `GET /composer/ready`: Composer DB readiness probe.
- `GET /composer/metrics`: In-process counters (`compositions_total`, `compositions_valid`, `compositions_invalid`, `revisions_saved`, `reproductions_matched`, `handoffs_attempted`, `handoffs_blocked`, `avg_compose_latency_ms`) and sanitized `recent_events` with `correlation_id`.
- `GET /composer/integrations`: Structured `IntegrationResult` matrix showing live vs blocked integrations, owners, and missing config.
- `GET /composer/pravah/telemetry`: Pravah-compatible observability payload (metrics, lifecycle events, ecosystem status).
- `GET /composer/kendra/summary`: Read-only executive summary for Niyantran Kendra.

## 2. Structured Logging & Correlation IDs
- `RequestLoggingMiddleware` (`app/request_logging.py`) attaches `X-Request-ID` to every response and logs structured JSON (`event`, `request_id`, `method`, `route`, `status_code`, `duration_ms`) without query parameters or secrets.
- `redact_secrets()` (`app/composer/security.py`) strips sensitive keys (`secret`, `token`, `password`, `api_key`, `authorization`, `private_key`, `credential`) from exports, evidence, and metric events.

## 3. Security & BIQOS Auth Modes (`BIQOS_AUTH_MODE`)
- `local` (default for loopback dev): uses request `policy_context`; still rejects `X-BIQOS-Tenant` mismatch (`403 TENANT_BOUNDARY_VIOLATION`).
- `trusted_gateway`: requires `X-BIQOS-Actor` and `X-BIQOS-Tenant`; derives permissions from `X-BIQOS-Permissions` header and rejects cross-tenant requests.
- `hmac`: requires `BIQOS_SHARED_SECRET` and valid HMAC-SHA256 `X-BIQOS-Signature` over `actor:tenant:jurisdiction:permissions`.

## 4. Incident & Rollback Procedures
See [DEPLOYMENT.md](DEPLOYMENT.md) for container build, startup verification, SQLite backup, and release rollback steps.
