# Testing & Verification Guide

## Running the Test Suite
From `composition-workspace/`:
```bash
.\.venv311\Scripts\python.exe -m pytest -v
```
(Or `python -B -m pytest -q --disable-warnings` in an environment with `requirements.txt` installed.)

## Test Coverage
- `tests/test_api.py` (27 tests): Baseline `Composition Workspace & Coordination Console` regression suite (users, documents, versions/restore, upload, comments, tasks, dashboard).
- `tests/test_composer.py` (11 tests):
  - Runtime identity, health, readiness
  - Snapshot ingestion & immutability (`409` on hash mismatch)
  - Discovery search/filter & capability detail
  - Determinism (shuffled manifest order yields identical `config_hash` and `graph_hash`) & topological `execution_order`
  - Negative tests: `MISSING_DEPENDENCY`, `CYCLIC_DEPENDENCY`, `SCHEMA_INCOMPATIBLE`, `PERMISSION_DENIED`, `TENANT_BOUNDARY_VIOLATION`, `CONFLICTING_CAPABILITY`
  - Save, revisioning, reproduction (`deterministic_match == True`), `v1` vs `v2` comparison, summary export, and TANTRA `blocked` hand-off
  - Live Capability Registry adapter (`HttpCapabilityRegistryAdapter`): fail-closed `503` when unconfigured, and live HTTP sync + `/api/composer/capabilities` search when `CAPABILITY_REGISTRY_URL` is configured
- `tests/test_capability_discovery.py` (6 tests): Query/filter combinations, deterministic ordering, unconfigured `503` guard.
- `tests/test_operations.py` (3 tests): `/healthz`, `/readyz`, structured `503` on DB failure, correlated `X-Request-ID` logging without query leakage.
