# Capability & Composition Contracts

Defined in `composition-workspace/app/composer/contracts.py`.

## 1. CapabilityManifest
Every capability in an authoritative `RegistrySnapshot` must declare:
- `capability_id` (str), `name` (str), `owner` (str), `layer` (str), `purpose` (str), `version` (semver str)
- `status`: `active` | `deprecated` | `unavailable`
- `interfaces`: list of `InterfaceContract` (`name`, `kind`: `api` | `event` | `schema`, `version`, `schema_ref`)
- `dependencies`: list of `DependencySpec` (`capability_id`, `version_constraint`, `required_interface`, `required_interface_version`, `optional`)
- `conflicts_with`: list of incompatible `capability_id`s
- `runtime_constraints`: key/value constraints (e.g. `exclusive_runtime_mode`)
- `authority_limits`: `owned_actions`, `prohibited_actions`, `required_permissions`, `allowed_tenants`, `allowed_jurisdictions`
- `tags`, `provenance_source`

## 2. Error Model (`ErrorCode`)
Composer never silently drops dependencies. Failures emit structured `Diagnostic` objects (`code`, `severity`, `message`, `capability_id`, `related_capability_id`, `details`):
- `MISSING_DEPENDENCY`
- `CYCLIC_DEPENDENCY` (includes exact cycle path in `details.cycle`)
- `VERSION_INCOMPATIBLE`
- `SCHEMA_INCOMPATIBLE`
- `DEPRECATED_CAPABILITY`
- `UNAVAILABLE_CAPABILITY`
- `PERMISSION_DENIED`
- `TENANT_BOUNDARY_VIOLATION`
- `CONFLICTING_CAPABILITY`
- `RUNTIME_CONSTRAINT_VIOLATION`
- `NO_ELIGIBLE_CAPABILITIES`
- `HANDOFF_BLOCKED`
- `REGISTRY_UNAVAILABLE`

## 3. Versioning & Determinism Contract
- `RegistrySnapshot.compute_hash()` produces a canonical SHA-256 over sorted manifests.
- `CompositionGraph.graph_hash` produces a canonical SHA-256 over sorted nodes, edges, topological `execution_order`, and `unresolved_items`.
- `CompositionConfig.config_hash` produces a canonical SHA-256 over objective (excluding ephemeral `correlation_id`), policy, snapshot hash, selected capabilities, `graph_hash`, contracts, and `is_valid`.
- `handoff_boundary.execution_mode` is always `"pre_execution_only"` and `composer_executes` is always `false`.
