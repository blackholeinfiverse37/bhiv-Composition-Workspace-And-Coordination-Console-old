# 05 — API (`05_api`)

**Owners:** Rhugved Chavan (core `/composer/*`), Aryan Sawant (`/api/composer/capabilities`, `/healthz`, `/readyz`, `/composer/local-demo`)

- Core Composer router (`/composer/identity`, `/health`, `/ready`, `/metrics`, `/integrations`, `/kendra/summary`, `/pravah/telemetry`, `/snapshots`, `/capabilities`, `/compose`, `/compositions/*`, `/evidence`, `/replay`, `/handoff`): [composer.py](../../composition-workspace/app/routers/composer.py).
- Authorized discovery router: [capabilities.py](../../composition-workspace/app/routers/capabilities.py).
- Full API reference: [API.md](../../API.md).
