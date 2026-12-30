# Architecture — BHIV Sovereign Agent Composer

**Engineering Owner:** Rhugved Chavan (Composer Core)  
**Implementation Support:** Aryan Sawant (UI/UX, packaging, operational probes, evidence)

## 1. Role in BHIV Ecosystem
Sovereign Agent Composer (`bhiv-sovereign-agent-composer`) is BHIV's **pre-execution capability-composition layer**. It discovers registered capabilities from an authoritative `RegistrySnapshot`, selects compatible capabilities for an objective, resolves transitive dependencies, validates compatibility and tenant/permission policies, generates a directed `CompositionGraph`, and exports a deterministic `CompositionConfig` for downstream governed execution by **TANTRA**.

It preserves and extends the baseline `Composition Workspace & Coordination Console` (users, documents, version snapshots/restore, comments, tasks, dashboard) without breaking existing endpoints.

## 2. Core Modules (`composition-workspace/app/composer/`)
| Module | Responsibility |
| :--- | :--- |
| `contracts.py` | `RuntimeIdentityCard`, `CapabilityManifest`, `RegistrySnapshot` (SHA-256 hash), `PolicyContext`, `ObjectiveSpec`, `Diagnostic` / `ErrorCode`, `CompositionGraph`, `CompositionConfig`, `TantraHandoffPort`. |
| `adapters.py` | `CapabilityRegistryPort` and `HttpCapabilityRegistryAdapter` (`CAPABILITY_REGISTRY_URL`, fail-closed `503` when unconfigured). |
| `discovery.py` | Deterministic search/filter (`discover_capabilities`) and detail lookup (`get_capability_detail`). |
| `dependency_engine.py` | Semver constraint matching, transitive DFS resolution, cycle/missing/incompatible/deprecated/unavailable diagnostics, and topological `build_composition_graph`. |
| `compatibility.py` | Tenant/jurisdiction boundary checks, permission checks, declared `conflicts_with`, interface/schema version compatibility, and exclusive runtime-mode checks. |
| `selector.py` | `compose_system` — deterministic candidate evaluation, `SelectionDecision` explainability, config generation, and canonical `config_hash`. |
| `store.py` | SQLModel/SQLite persistence (`RegistrySnapshotRecord`, `CompositionRecord`, `CompositionRevision`), revision comparison, deterministic reproduction, and JSON/Markdown export. |
| `local_demo.py` | Opt-in (`COMPOSER_LOCAL_DEMO=1`), loopback-only validation demo using `demo_snapshot.json`. |

## 3. Data Flow
1. **Snapshot Ingest / Sync:** `POST /composer/snapshots` or `POST /composer/snapshots/sync` (via `HttpCapabilityRegistryAdapter`) stores an immutable `RegistrySnapshot`.
2. **Discovery:** `GET /composer/capabilities` (or `GET /api/composer/capabilities`) searches manifests deterministically.
3. **Composition & Validation:** `POST /composer/compose` runs `compose_system` -> `resolve_dependencies` -> `validate_compatibility` -> `build_composition_graph` -> `CompositionConfig`.
4. **Persistence & Reproduction:** `save_composition_revision`, `compare_revisions`, `reproduce_revision` (verifies `config_hash` and `graph_hash` equality).
5. **Hand-off Boundary:** `POST /composer/compositions/{id}/handoff` rejects invalid configs (`422 HANDOFF_BLOCKED`) and routes valid configs through `TantraHandoffPort` (`blocked` until live TANTRA endpoint is configured).
