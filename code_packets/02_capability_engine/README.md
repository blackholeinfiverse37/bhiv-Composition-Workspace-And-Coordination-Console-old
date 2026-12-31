# 02 — Capability Engine (`02_capability_engine`)

**Owners:** Rhugved Chavan (selector & snapshot discovery), Aryan Sawant (UI search & `/api/composer/capabilities` adapter route)

- Snapshot discovery & filtering: [discovery.py](../../composition-workspace/app/composer/discovery.py) and [capability_discovery.py](../../composition-workspace/app/capability_discovery.py).
- Deterministic selector & explainability (`SelectionDecision` for every candidate): [selector.py](../../composition-workspace/app/composer/selector.py).
- Live registry HTTP adapter (`HttpCapabilityRegistryAdapter`): [adapters.py](../../composition-workspace/app/composer/adapters.py).
