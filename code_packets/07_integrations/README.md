# 07 — Integrations (`07_integrations`)

**Owners:** Rhugved Chavan (adapter contracts & fail-closed ports), Aryan Sawant (wiring & integration evidence), Counterparts (Raj — Kendra, Rayyan/Alay — Pravah, BIQOS/Registry/TANTRA/Bucket owners)

- Live fail-closed HTTP adapters (`HttpCapabilityRegistryAdapter`, `HttpTantraHandoffAdapter`, `HttpBucketEvidenceAdapter`) and full Section 5 matrix (`build_ecosystem_matrix`): [adapters.py](../../composition-workspace/app/composer/adapters.py).
- Read-only counterpart endpoints: `GET /composer/kendra/summary`, `GET /composer/pravah/telemetry`, `GET /composer/integrations`.
- Integration status & blockers: [INTEGRATION.md](../../INTEGRATION.md).
