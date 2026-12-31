# Ecosystem Integration & Blockers

Per the execution specification, no integration is marked complete without end-to-end live endpoint/event/SDK proof.

## Live Adapters Implemented & Verified
- **Bucket + Replay (`http://163.128.209.18:8012` — LIVE PROVEN):**
  - `HttpBucketEvidenceAdapter` (`composition-workspace/app/composer/adapters.py`) aligns to Bucket's `ArtifactEnvelope` (`GET /bucket/latest-hash` -> `POST /bucket/artifact` -> `GET /bucket/artifact/{id}` -> `POST /bucket/validate-replay`) and live agent catalog (`GET /agents`, mapped via `POST /composer/snapshots/sync-bucket`).
  - **Live Proof (`evidence/demo/bucket-tantra-live.json`):** Synced 14 live registered BHIV agents (`snap-bucket-live-01`), composed `bhiv.agent.cashflow_analyzer` + `bhiv.agent.workflow_agent`, wrote artifact `evd-192687de37ff86b5` (`status: "live"`, hash `57c4ac89eb50f876...`), verified read-back at `/bucket/artifact/evd-192687de37ff86b5`, and passed `/bucket/validate-replay` (`valid: true`).
- **Capability Registry (`app/composer/adapters.py`):**
  - `HttpCapabilityRegistryAdapter` reads `CAPABILITY_REGISTRY_URL`, `CAPABILITY_REGISTRY_TOKEN`, and `CAPABILITY_REGISTRY_TIMEOUT_SECONDS`. Fails closed (`503`) when unconfigured.
- **TANTRA Hand-off (`http://163.128.209.18:3009` — UNAVAILABLE / BLOCKED):**
  - `HttpTantraHandoffAdapter` probes `/health` and posts validated `CompositionConfig` to `/handoff`.
  - **Harness Result (`evidence/demo/bucket-tantra-live.json`):** `163.128.209.18:3009` actively refused TCP connections (`[WinError 10061]`), so `TANTRA / Workflow Executor` remains `unavailable` / **BLOCKED** until TANTRA runtime owners start the service and confirm the hand-off endpoint contract.
- **MDU — BHIV Intelligence Data Universe Registry (`https://parakosha.blackholeinfiverse.com/api/v1` — HEALTH REACHABLE, AUTH BLOCKED):**
  - `HttpMduAdapter` aligns to MDU's OpenAPI V1 (`/health`, `/api/v1/discovery/summary`, `/api/v1/artifacts/summary`, `/api/v1/artifacts/?artifact_type=CAPABILITY`, `/api/v1/discovery/provenance/validate/{dataset_id}`) using the `X-API-Key` header (`MDU_API_KEY`).
  - **Harness Result (`evidence/demo/mdu-live-probe.json`):** `GET /health` returned `200` (`version=1.0.0`, `database=healthy`, `gc_shakti=reachable`), and `/api/v1/openapi.json` returned `200`, while `/api/v1/discovery/summary` returned `401` (`Missing or invalid API key. Provide a valid X-API-Key header.`). Blocked only on receiving a provisioned `MDU_API_KEY`.

## Integration Matrix & Current Status
| Integration | Status | Owner | Evidence / Next Action |
| :--- | :--- | :--- | :--- |
| Bucket + Replay | **Live Verified** | Bucket / Replay Owners | Live E2E proof captured in `evidence/demo/bucket-tantra-live.json`. |
| MDU (`parakosha.blackholeinfiverse.com`) | **Adapter Wired / Key Blocked** | MDU Owners | `/health` & `/api/v1/openapi.json` verified `200` (`evidence/demo/mdu-live-probe.json`); needs `MDU_API_KEY` (`X-API-Key`). |
| TANTRA / Workflow Executor | **Unavailable / Blocked** | TANTRA / Runtime Owners | `http://163.128.209.18:3009` refused connection (`WinError 10061`). |
| Capability Registry | **Adapter wired; URL blocked** | Registry / Agent Fabric Owners | Provide `CAPABILITY_REGISTRY_URL` & token (Bucket `/agents` sync is live as fallback). |
| BIQOS / CXO Suite | **Blocked** | BIQOS / CXO Owners | Provide staging URL, SSO/identity token contract, and catalogue registration. |
| Runtime Registry / Agent Fabric | **Blocked** | Agent Fabric Owners | Provide `AGENT_FABRIC_URL`. |
| Niyantran Kendra | **Blocked** | Raj & Kendra Team | Agree control-centre UI placement and verify `/composer/kendra/summary`. |
| Pravah / InsightFlow | **Blocked** | Rayyan / Alay & Pravah Team | Provide `PRAVAH_URL` / `INSIGHTFLOW_URL` and verify `/composer/pravah/telemetry`. |
