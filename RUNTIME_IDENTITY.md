# Runtime Identity Card — BHIV Sovereign Agent Composer

Exposed programmatically at `GET /composer/identity` (`RuntimeIdentityCard` in `composition-workspace/app/composer/contracts.py`).

## Identity
- **Service ID:** `bhiv-sovereign-agent-composer`
- **Name:** BHIV Sovereign Agent Composer (Agent Selector Layer)
- **Version:** `1.0.0`
- **Engineering Owner:** Rhugved Chavan
- **Role:** `pre_execution_composition_layer`

## Authority Owned
- `capability_discovery_from_authoritative_snapshot`
- `deterministic_capability_selection`
- `transitive_dependency_resolution`
- `compatibility_and_policy_validation`
- `composition_graph_generation`
- `versioned_runtime_configuration_export`

## Authority Explicitly NOT Owned
| Domain | Authoritative Owner |
| :--- | :--- |
| Workflow Execution | TANTRA / Workflow Executor |
| Strategy | TMS |
| Governance / Approval | GC |
| Canonical Schemas & Provenance | MDU |
| Authoritative Capability Registry | Capability Registry / Agent Fabric |
| Canonical Evidence & Replay | Bucket + Replay |
| Observability & Telemetry | InsightFlow + Pravah |
| Executive Control UI | Niyantran Kendra |

## Explicit Non-Goals
- No autonomous workflow execution
- No LLM/chatbot reasoning brain
- No silent permission granting or governance decisions
- No shadow capability registry
