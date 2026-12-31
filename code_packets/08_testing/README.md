# 08 — Testing (`08_testing`)

**Owners:** Rhugved Chavan (core determinism, negative, security, replay, adapter tests), Aryan Sawant (discovery, ops, browser smoke tests)

- `tests/test_api.py`: 27 baseline regression tests.
- `tests/test_composer.py`: deterministic selection, transitive dependency resolution, negative diagnostics, BIQOS HMAC/gateway security, secret redaction, evidence/replay, metrics, Kendra/Pravah surfaces, and live HTTP adapters.
- `tests/test_capability_discovery.py` (6 tests) & `tests/test_operations.py` (3 tests) & `tests/browser_smoke.py`.
- Guide: [TESTING.md](../../TESTING.md).
