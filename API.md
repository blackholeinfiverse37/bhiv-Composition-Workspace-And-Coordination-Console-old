# API Reference — Sovereign Agent Composer

Base server: FastAPI (`composition-workspace/app/main.py`). Interactive OpenAPI docs: `/docs`.

## Composer Core Endpoints (`app/routers/composer.py`)
| Method & Path | Purpose |
| :--- | :--- |
| `GET /composer/identity` | Returns `RuntimeIdentityCard` and authority boundaries. |
| `GET /composer/health` | Returns service health and honest ecosystem integration status (`live_configured` vs `blocked_*`). |
| `GET /composer/ready` | Verifies SQLite DB connectivity. |
| `GET /composer/metrics` | Returns operational metrics (`compositions_total`, latency, hand-off counts) and sanitized lifecycle events. |
| `GET /composer/integrations` | Returns Section 5 integration matrix (`IntegrationResult` per system). |
| `GET /composer/kendra/summary` | Read-only executive summary for Niyantran Kendra (compositions, validation state, unresolved deps, integration health). |
| `GET /composer/pravah/telemetry` | Operational telemetry & correlated lifecycle events for Pravah. |
| `GET /composer/mdu/summary` | Fetches live discovery & canonical artifact summaries from MDU Registry V1 (`X-API-Key` required). |
| `POST /composer/snapshots` | Ingests an immutable `RegistrySnapshot` (409 if same ID with different content hash). |
| `POST /composer/snapshots/sync` | Pulls latest snapshot from `CAPABILITY_REGISTRY_URL` via `HttpCapabilityRegistryAdapter` (503 if unconfigured). |
| `POST /composer/snapshots/sync-bucket` | Pulls live registered BHIV agents from Bucket `GET /agents` (`BUCKET_URL`) and persists as a `RegistrySnapshot`. |
| `POST /composer/snapshots/sync-mdu` | Pulls canonical `CAPABILITY` artifacts from MDU `/api/v1/artifacts/` (`MDU_API_KEY` required) and persists as a `RegistrySnapshot`. |
| `GET /composer/snapshots` | Lists ingested snapshots. |
| `GET /composer/snapshots/{snapshot_id}` | Returns full `RegistrySnapshot`. |
| `GET /composer/capabilities` | Searches/filters capabilities in a `snapshot_id` (`query`, `layer`, `owner`, `status`, `tag`, `tenant_id`, `jurisdiction`). |
| `GET /composer/capabilities/{capability_id}` | Returns manifest detail for a capability. |
| `POST /composer/compose` | Runs deterministic selection, dependency resolution, compatibility validation, and graph/config generation (`save=true` persists revision). |
| `GET /composer/compositions` | Lists saved compositions (optional `tenant_id` filter). |
| `GET /composer/compositions/{composition_uid}` | Fetches latest or specific `?version=` `CompositionConfig`. |
| `POST /composer/compositions/{composition_uid}/revisions` | Creates a new revision for a saved composition. |
| `POST /composer/compositions/{composition_uid}/reproduce` | Re-runs composition from stored inputs + snapshot and verifies `config_hash` & `graph_hash` match. |
| `GET /composer/compositions/{composition_uid}/evidence` | Reconstructs full lifecycle evidence, verifies hashes, and submits to Bucket if `BUCKET_URL` is configured. |
| `POST /composer/compositions/{composition_uid}/replay` | Replays stored lifecycle steps with cryptographic hash verification (read-only reconstruction). |
| `GET /composer/compositions/{composition_uid}/compare?v1=1&v2=2` | Compares two revisions (added/removed/changed capabilities, hash & validity diffs). |
| `GET /composer/compositions/{composition_uid}/export?format=json\|summary` | Exports `CompositionConfig` JSON or human-readable Markdown summary. |
| `POST /composer/compositions/{composition_uid}/handoff` | Enforces pre-execution validity (422 if invalid) and invokes `TantraHandoffPort` (`blocked` until live TANTRA endpoint is configured). |

## Live Registry Discovery & Ops Endpoints
| Method & Path | Purpose |
| :--- | :--- |
| `GET /api/composer/capabilities` | Searches live Capability Registry via `HttpCapabilityRegistryAdapter` (503 `capability_registry_unavailable` if unconfigured). |
| `GET /healthz` | Process liveness probe. |
| `GET /readyz` | Database readiness probe with `X-Request-ID`. |
| `POST /composer/local-demo/validate` | Opt-in (`COMPOSER_LOCAL_DEMO=1`), loopback-only demo endpoint. |
