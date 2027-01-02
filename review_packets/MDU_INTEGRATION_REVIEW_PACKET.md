# MDU Integration Review Packet — BHIV Sovereign Agent Composer

**Status:** Phase 1 (Learn) & Phase 2 (Build — Proposal & Contract Design) Complete | **Phase 3 (Live Integration): BLOCKED Pending Review & Approval**  
**Primary Author:** Rhugved Chavan (Agent Composer Engineering Owner)  
**Review & Coordination:** Aryan Sawant (Engineering & Integration Support), Nupur (MDU / Semantic Interface Coordination), Alay (Integration & Security Coordination)  
**Target Service:** MDU — BHIV Intelligence Data Universe Registry V1 (`https://parakosha.blackholeinfiverse.com`, Base URL `https://parakosha.blackholeinfiverse.com/api/v1`)

---

## 1. Assignment and Purpose Statement

- **Assignment Reference:** *BHIV Sovereign Agent Composer — Full-Spectrum Development Completion, BIQOS Integration & Production Handover* (Execution Task, Sections 3, 5, 11 & 12) and the *MDU Integration Assessment* directive.
- **Purpose:** Formally evaluate, specify, and govern how **BHIV Sovereign Agent Composer (`bhiv-sovereign-agent-composer`)** participates with **MDU** within the wider BIQOS constitutional architecture.
- **Core Principle:** Agent Composer is a **pre-execution deterministic capability-composition layer** (discovery, selection, dependency resolution, compatibility validation, graph & config export). It must **consume** MDU’s canonical schemas, semantic/contract definitions, and provenance validation without duplicating MDU semantics, without turning MDU into a parallel Capability Registry, and without requesting unnecessary write privileges (`CONTRIBUTOR`).

---

## 2. Current-State Architecture and Implementation Assessment

### 2.1 Existing Composer State (`main` @ `ffc9b5f`)
- **Core Engine (`composition-workspace/app/composer/`):** Deterministic selection (`selector.py`), transitive dependency resolution & directed graph (`dependency_engine.py`), compatibility & tenant/permission validation (`compatibility.py`), BIQOS header/HMAC auth & secret redaction (`security.py`), versioned SQLite persistence & reproduction (`store.py`), and operational metrics (`metrics.py`).
- **Live Verified Integration:** **Bucket + Replay** (`http://163.128.209.18:8012`) is live-verified end-to-end (evidence artifact `evd-192687de37ff86b5` persisted & read back; `/bucket/validate-replay` passed).
- **Existing MDU Adapter (`adapters.py`):** `HttpMduAdapter` is implemented against MDU OpenAPI V1 (`/health`, `/api/v1/discovery/summary`, `/api/v1/artifacts/summary`, `/api/v1/artifacts/`, `/api/v1/discovery/provenance/validate/{dataset_id}`).
  - **Live Probe (`evidence/demo/mdu-live-probe.json`):** `GET /health` returns `200` (`version=1.0.0`, `database=healthy`, `gc_shakti=reachable`); `GET /api/v1/openapi.json` returns `200`; `/api/v1/*` returns `401` (`Missing or invalid API key. Provide a valid X-API-Key header.`).
- **Important Architectural Correction Identified in Phase 1:**
  - The current `POST /composer/snapshots/sync-mdu` route in `app/routers/composer.py` maps MDU `CAPABILITY` artifacts into a `RegistrySnapshot`. Per the MDU Assessment directive, **capability discovery must remain aligned with Capability Registry and Agent Fabric — MDU must NOT become a parallel capability registry**. Therefore, live MDU consumption must be scoped strictly to **schema, canonical artifact/contract interpretation, and provenance validation**, while capability discovery stays with Capability Registry / Agent Fabric.

### 2.2 Requirement Breakdown (A / B / C / D)

| Category | Business & Technical Purpose | Data Required | System of Record (Owner) | Exposed by Existing BIQOS Capability? | Direct MDU Access Needed? | Read / Write |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **A. Metadata & Schema Discovery** | Validate that data schemas & canonical dataset refs declared in capability interfaces exist and are `ACTIVE`/`FROZEN` before marking a composition valid. | Dataset metadata (`canonical_id`, `status`, `version`), schema definitions (`schema_version`, `field_definitions`, `compatibility_rules`, `status`). | **MDU** | **No** (BIQOS gateway / Capability Registry do not currently proxy MDU schema definitions). | **Yes (Read-Only)** — unless BIQOS exposes an approved schema-lookup proxy. | **Read-only (`VIEWER`)** |
| **B. Artifact Summaries & Semantic Interpretation** | Read canonical `CONTRACT`, `SEMANTIC`, and `AUTHORITY` definitions referenced by capabilities so Composer preserves MDU semantics without redefining them. | Canonical artifact summary & metadata (`canonical_id`, `artifact_type`, `version`, `status`), **not** capability inventory replacement. | **MDU** | **No** | **Yes (Read-Only)** — scoped to referenced canonical contracts/semantics. | **Read-only (`VIEWER`)** |
| **C. Schema & Provenance Validation** | Verify provenance chain integrity and dataset trust/replay-safety status before approving a composition for TANTRA hand-off. | Provenance validation result (`valid`, chain continuity) and provenance lineage records. | **MDU** | **No** (Bucket validates *artifact storage* chain; MDU validates *dataset/schema provenance* semantics). | **Yes (Read-Only)** | **Read-only (`VIEWER`)** |
| **D. Provenance or Lineage Event Submission** | Record composition lifecycle evidence or lineage events. | Composition inputs, hashes, decisions, and outputs. | **Bucket** (canonical evidence storage) & **MDU** (dataset provenance). | **Yes — Bucket** (`http://163.128.209.18:8012/bucket/artifact`) already handles Composer’s canonical evidence storage. | **No — NOT required at this stage.** | **Write (`CONTRIBUTOR`) — NOT REQUESTED** |

---

## 3. Existing BIQOS Capability Reuse Assessment

| Capability / Information | Existing Owner / Surface | Reuse Decision |
| :--- | :--- | :--- |
| **Agent & Capability Discovery** | Capability Registry & Agent Fabric (with Bucket `GET /agents` live fallback) | **Reuse existing surfaces.** Do not use MDU as a capability registry. |
| **Canonical Evidence Storage** | Bucket (`http://163.128.209.18:8012`) | **Reused & live-verified.** Composer writes `composition_evidence` artifacts to Bucket. |
| **Historical Reconstruction** | Replay + Bucket `/bucket/validate-replay` | **Reused & live-verified.** |
| **Identity & Authorization** | BIQOS SSO / Gateway (`BIQOS_AUTH_MODE=trusted_gateway\|hmac`) & GC | **Reuse BIQOS identity.** Direct MDU `X-API-Key` is proposed only because no live BIQOS-governed MDU proxy exists yet; if BIQOS provides a brokered capability later, `HttpMduAdapter` will repoint to it. |
| **Canonical Schemas & Dataset Provenance** | MDU (`parakosha.blackholeinfiverse.com/api/v1`) | **No existing BIQOS proxy available.** Direct read-only (`VIEWER`) MDU integration is justified for Categories A, B, and C. |

---

## 4. MDU Integration Architecture and Sequence Diagram

Composer participates as a read-only consumer of MDU during **compatibility & provenance validation**, while capability discovery comes from Capability Registry / Agent Fabric and evidence persistence goes to Bucket.

```mermaid
sequenceDiagram
    participant User as BIQOS Operator
    participant Comp as Agent Composer
    participant Reg as Capability Registry / Agent Fabric
    participant MDU as MDU Registry V1 (VIEWER)
    participant Bucket as Bucket (Append-Only Evidence)
    participant Tantra as TANTRA (Execution Boundary)

    User->>Comp: POST /composer/compose (objective + policy)
    Comp->>Reg: Fetch authoritative capability manifests
    Reg-->>Comp: RegistrySnapshot
    Comp->>Comp: Deterministic selection + dependency graph
    Comp->>MDU: GET /api/v1/schemas/dataset/{id} (X-API-Key)
    MDU-->>Comp: SchemaResponse (version, compatibility_rules, status)
    Comp->>MDU: GET /api/v1/discovery/provenance/validate/{id}
    MDU-->>Comp: Provenance validation result
    Comp->>Comp: Validate compatibility -> CompositionConfig + config_hash
    Comp->>Bucket: POST /bucket/artifact (composition_evidence)
    Bucket-->>Comp: Stored artifact hash
    Comp-->>User: CompositionConfig (ready_for_handoff=true)
    User->>Comp: POST /composer/compositions/{id}/handoff
    Comp->>Tantra: Submit validated CompositionConfig (pre-execution only)
```

---

## 5. API Endpoint and Request/Response Contract

Verified directly against `https://parakosha.blackholeinfiverse.com/api/v1/openapi.json` (`BHIV Intelligence Data Universe Registry`, v1.0.0):

| Operation | Method & Path (MDU) | Auth | Key Request Params | Key Response Fields |
| :--- | :--- | :--- | :--- | :--- |
| Health Check | `GET /health` | None | — | `status`, `version`, `checks.database`, `checks.gc_shakti` |
| Registry Summary | `GET /api/v1/discovery/summary` | `X-API-Key` (`VIEWER`) | — | Dataset/trust summary counts |
| Dataset Lookup | `GET /api/v1/datasets/canonical/{canonical_id}` | `X-API-Key` (`VIEWER`) | `canonical_id` (path) | `id` (UUID), `canonical_id`, `version`, `status` (`ACTIVE`\|`DEPRECATED`\|`ARCHIVED`\|`UNDER_REVIEW`) |
| Dataset Schemas | `GET /api/v1/schemas/dataset/{dataset_id}` | `X-API-Key` (`VIEWER`) | `dataset_id` (UUID path) | List of `SchemaResponse`: `id`, `schema_version`, `status` (`DRAFT`\|`ACTIVE`\|`FROZEN`\|`RETIRED`), `field_definitions`, `compatibility_rules` |
| Provenance Validation | `GET /api/v1/discovery/provenance/validate/{dataset_id}` | `X-API-Key` (`VIEWER`) | `dataset_id` (UUID path) | Provenance chain validity & lineage status |
| Artifact Lookup | `GET /api/v1/artifacts/canonical/{canonical_id}` | `X-API-Key` (`VIEWER`) | `canonical_id` (path) | `ArtifactResponse`: `id`, `canonical_id`, `artifact_type` (`SEMANTIC`\|`CONTRACT`\|`AUTHORITY`...), `version`, `status` |
| Artifact Summary | `GET /api/v1/artifacts/summary` | `X-API-Key` (`VIEWER`) | — | Canonical artifact counts |

- **Error & Retry Contract:**
  - `401` / `403` (missing/invalid key or insufficient role): **Fail closed immediately, do not retry.**
  - `404` (referenced canonical ID/schema missing): **Emit structured `SCHEMA_INCOMPATIBLE` / `MISSING_DEPENDENCY` diagnostic; mark composition invalid.**
  - `5xx` / timeout: Bounded timeout (`5.0s`), at most 1 idempotent `GET` retry with backoff; if still unreachable, fail closed (`503 mdu_unreachable`) and never mark composition valid by assumption.
- **Tenant & Jurisdiction Isolation:** Composer enforces `PolicyContext.tenant_id` and `jurisdiction` before and after MDU checks; MDU responses are never cached across tenants without tenant-scoped keys.

---

## 6. Permission and Authorization Matrix

| Role in MDU | Scope in MDU OpenAPI | Requested by Composer? | Allowed Operations | Rationale |
| :--- | :--- | :--- | :--- | :--- |
| **`VIEWER`** | Read-only | **YES (Requested)** | `GET` on `/discovery/summary`, `/datasets/canonical/*`, `/schemas/*`, `/discovery/provenance/validate/*`, `/artifacts/summary`, `/artifacts/canonical/*` | Minimum privilege needed to validate schemas, contracts, and provenance without drift. |
| **`CONTRIBUTOR`** | Read and write | **NO (Explicitly Excluded)** | None | No production provenance writes are authorized; Composer writes composition evidence to **Bucket**. |
| **`GOVERNANCE_REVIEWER`** | Trust transitions, schema freeze, onboarding | **NO** | None | Governance authority belongs strictly to **GC / MDU**. |
| **`REGISTRY_ADMIN`** | Audit endpoints | **NO** | None | Admin authority belongs strictly to **MDU Owners**. |

---

## 7. Service Identity and Key-Management Design

| Attribute | Proposed Specification |
| :--- | :--- |
| **Consumer Service Identity** | `bhiv-sovereign-agent-composer` (Runtime Identity Card: `GET /composer/identity`) |
| **Business & Technical Purpose** | Read-only schema, canonical contract, and provenance validation during pre-execution agent composition. |
| **Required Permission Level** | `VIEWER` only (read-only). |
| **Authorization Source & Approval** | Requires review & sign-off by **MDU Owners**, **Alay** (Security Coordination), and **GC** (if required). |
| **Key Owner & Issuing Authority** | MDU Registry Owners (`parakosha.blackholeinfiverse.com`). |
| **Key Storage & Secret Management** | Injected exclusively via deployment environment variable `MDU_API_KEY` (outside Git, `.env` excluded from VCS); redacted from all logs, exports, and metrics via `redact_secrets()`. |
| **Rotation & Revocation** | Zero-downtime rotation by updating `MDU_API_KEY` in secret store/env and restarting container; immediate revocation via MDU key disablement (Composer fails closed with `401`/`503`). |
| **Audit & Traceability** | Every outbound MDU request includes `X-Request-ID` (`correlation_id`) matching Composer’s `RequestLoggingMiddleware` and MDU `/api/v1/audit/logs`. |
| **Environment Separation** | Separate `VIEWER` keys for `dev`, `staging`, and `prod` — dev/local keys must never point to production MDU. |

---

## 8. Provenance and Evidence-Handling Design

Responsibilities remain strictly separated across the 4 constitutional systems:
1. **MDU:** Owns canonical schema definitions, semantic/contract artifacts, and dataset provenance validation (`GET /api/v1/discovery/provenance/validate/{dataset_id}`).
2. **Bucket:** Owns immutable append-only storage of Composer’s `composition_evidence` artifacts (`POST /bucket/artifact` with `ArtifactEnvelope` and server-computed SHA-256 chain).
3. **Replay:** Reconstructs historical composition lifecycles (`POST /composer/compositions/{uid}/replay` + Bucket `/bucket/validate-replay`) to prove *what happened*, without granting legitimacy.
4. **GC:** Retains governance and authorization authority; Composer surfaces requirements and diagnostics without self-authorizing.

---

## 9. Security and Failure-Handling Assessment

- **No Secrets in Logs/Exports:** `redact_secrets()` (`app/composer/security.py`) strips `api_key`, `token`, `secret`, `password`, `authorization`, `credential` from all responses, evidence, and metric events; `RequestLoggingMiddleware` omits query strings and headers.
- **Fail-Closed Behavior:** Unconfigured `MDU_API_KEY` -> `401 mdu_api_key_required`; invalid key -> `401/403 mdu_unauthorized`; unreachable MDU -> `503 mdu_unreachable`. Composer **never** marks a schema/provenance check as passed when MDU is unreachable.
- **No Shadow Registry:** Composer does not persist MDU schemas as an independent truth; snapshots record `provenance_source` and `snapshot_hash` for deterministic reproducibility only.

---

## 10. Integration and Test Plan (Phase 4 — After Approval)

1. **Authorized `VIEWER` Access:** Verify `GET /api/v1/discovery/summary`, `/schemas/dataset/{id}`, `/discovery/provenance/validate/{id}`, and `/artifacts/canonical/{id}` return `200` with `X-Request-ID` correlated.
2. **Unauthorized & Insufficient Role:** Verify missing/invalid key returns `401` and write attempts (`POST /api/v1/artifacts/{id}/provenance`) are never attempted and would return `403` on a `VIEWER` key.
3. **Schema Compatibility & Version Conflict:** Verify `RETIRED`/`DRAFT` or incompatible `compatibility_rules` trigger `SCHEMA_INCOMPATIBLE` in Composer.
4. **Invalid Provenance:** Verify failed MDU provenance validation blocks composition validity (`is_valid=false`) and blocks TANTRA hand-off (`422 HANDOFF_BLOCKED`).
5. **Tenant Isolation & Failure Recovery:** Verify cross-tenant requests are rejected (`403 TENANT_BOUNDARY_VIOLATION`) and MDU outage yields safe `503` without corrupting saved compositions.

---

## 11. Ownership and Dependency Map

| Workstream | Owner | Responsibilities |
| :--- | :--- | :--- |
| **Agent Composer Core & MDU Proposal** | **Rhugved Chavan** | Current-state discovery, MDU requirement analysis (A–D), contract spec, `HttpMduAdapter`, core engine & deterministic tests. |
| **Engineering & Integration Support** | **Aryan Sawant** | Architecture/contract review, UI integration, test automation, Docker/deployment packaging, demo evidence. |
| **MDU / Semantic Interface Coordination** | **Nupur** | Confirm MDU OpenAPI V1 contracts, canonical schema/provenance semantics, and any existing BIQOS reusable services. |
| **Integration & Security Coordination** | **Alay** | Review service identity, `VIEWER` permission boundary, secret lifecycle, audit correlation, and BIQOS security alignment. |
| **Approvals & Key Provisioning** | **MDU Owners + GC / Security Owners** | Review this packet and issue `VIEWER` `X-API-Key` for staging verification. |

---

## 12. Known Gaps, Blockers and Approval Requirements

1. **Approval Gate (Blocker):** `MDU_API_KEY` (`VIEWER` role) will not be issued until Nupur, Alay, MDU Owners, and Rhugved/Aryan complete review of this packet.
2. **Code Alignment Pending Phase 3 Approval:** Once approved, remove/deprecate `sync-mdu` capability-registry mapping (`POST /composer/snapshots/sync-mdu`) and scope `HttpMduAdapter` strictly to **schema, canonical contract, and provenance validation** during `compose_system` / `validate_compatibility`.
3. **External Blockers:** BIQOS staging SSO/gateway, Capability Registry URL, Agent Fabric URL, TANTRA (`163.128.209.18:3009` refusing connections), Niyantran Kendra, and Pravah remain blocked on their respective owners.
