# 03 — Dependency Engine (`03_dependency_engine`)

**Owner:** Rhugved Chavan

- Semver constraint parsing (`>=`, `<=`, `>`, `<`, `==`, `!=`, `^`, ranges), deterministic transitive DFS resolution, and cycle/missing/version/deprecated/unavailable diagnostics: [dependency_engine.py](../../composition-workspace/app/composer/dependency_engine.py).
- Directed `CompositionGraph` builder with topological `execution_order` and canonical SHA-256 `graph_hash`.
- Compatibility, interface/schema version, permission, tenant/jurisdiction, and runtime-mode validator: [compatibility.py](../../composition-workspace/app/composer/compatibility.py).
