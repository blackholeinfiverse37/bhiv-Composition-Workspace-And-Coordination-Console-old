# 01 — Runtime Identity (`01_runtime_identity`)

**Owner:** Rhugved Chavan

- Formal `RuntimeIdentityCard` in [contracts.py](../../composition-workspace/app/composer/contracts.py) (`service_id: bhiv-sovereign-agent-composer`, `role: pre_execution_composition_layer`).
- Explicit `authority_owned` vs `authority_not_owned` boundaries (TMS, GC, MDU, TANTRA, Capability Registry, Bucket+Replay, InsightFlow+Pravah, Niyantran Kendra).
- Exposed via `GET /composer/identity` and documented in [RUNTIME_IDENTITY.md](../../RUNTIME_IDENTITY.md).
