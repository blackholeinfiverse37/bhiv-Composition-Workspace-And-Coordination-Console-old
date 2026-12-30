# Ecosystem Integration & Blockers

Per the execution specification, no integration is marked complete without end-to-end live endpoint/event/SDK proof.

## Live Adapters Implemented
- **Capability Registry (`app/composer/adapters.py`):**
  - `HttpCapabilityRegistryAdapter` reads `CAPABILITY_REGISTRY_URL`, `CAPABILITY_REGISTRY_TOKEN`, and `CAPABILITY_REGISTRY_TIMEOUT_SECONDS`.
  - Wired into `POST /composer/snapshots/sync` and `GET /api/composer/capabilities`.
  - **Fail-closed:** When `CAPABILITY_REGISTRY_URL` is unset or unreachable, endpoints return HTTP `503` (`capability_registry_unavailable` / `capability_registry_unreachable`) rather than fabricating inventory.
- **TANTRA Hand-off (`app/composer/contracts.py`):**
  - `TantraHandoffPort` / `UnconfiguredTantraHandoffAdapter` wired into `POST /composer/compositions/{composition_uid}/handoff`.
  - Blocks invalid configs (`422 HANDOFF_BLOCKED`) and returns `IntegrationResult(status="blocked")` until live TANTRA endpoint/auth are supplied.

## Integration Matrix & Current Status
| Integration | Status | Owner | Missing Contract / Next Action |
| :--- | :--- | :--- | :--- |
| Capability Registry | **Adapter wired; live URL blocked** | Registry / Agent Fabric owners | Provide `CAPABILITY_REGISTRY_URL`, auth token, and sandbox access. |
| BIQOS / CXO Suite | **Blocked** | BIQOS / CXO owners | Provide staging URL, SSO/identity token contract, and catalogue registration. |
| TANTRA / Workflow Executor | **Blocked** | TANTRA / Runtime owners | Provide live hand-off endpoint, auth, and execution-reference schema. |
| TMS / GC / MDU | **Blocked** | TMS / GC / MDU owners | Provide live strategy, governance, and schema/provenance endpoints. |
| Bucket + Replay | **Blocked** | Bucket / Replay owners | Provide immutable evidence write & replay endpoints. |
| Niyantran Kendra | **Blocked** | Raj & Kendra team | Agree control-centre UI placement and status/event contract. |
| Pravah / InsightFlow | **Blocked** | Rayyan / Alay & Pravah team | Provide telemetry/health/trace-correlation ingestion endpoints. |
