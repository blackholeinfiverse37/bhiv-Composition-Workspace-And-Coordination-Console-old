# Agent Composer review packet

Scope is Aryan's local implementation, integration preparation, testing and deployment handover. Rhugved's core commit `86a176e` is integrated. The browser selects an ingested snapshot, searches its manifests, assembles a draft, and submits it to the core for validation.

## Run and review

1. Follow the [startup guide](../README.md). Start from `composition-workspace`.
2. Open **Composer**. Enter an objective, choose an ingested snapshot, add a capability and select **Validate draft**. An empty local database shows a message requesting a snapshot.
3. Run `python -B -m pytest -q --disable-warnings` from `composition-workspace`. The current result is 47 passed, including Rhugved's engine and registry adapter tests.
4. Run `node --check static/app.js` from the same directory. See the [demo guide](../evidence/demo/README.md) for local HTTP proof and its scope.

## Entry points

| Entry point | Behavior |
| --- | --- |
| `GET /` | Serves the workspace with the Composer tab. |
| `GET /composer/snapshots` | Lists ingested snapshots for the local workspace. |
| `GET /composer/capabilities?snapshot_id=…` | Searches the chosen snapshot. |
| `POST /composer/compose` | Validates the draft and returns graph, decisions and diagnostics. Browser requests use `save: false` and the core's default policy context. |
| `GET /api/composer/capabilities?query=report&status=active` | Accepts optional query, owner, layer and status filters. Returns the snapshot ID and matching summaries when an authorized snapshot is supplied. |
| `GET /healthz` | Returns process liveness. |
| `GET /readyz` | Returns database readiness or a structured 503 response. |

A discovery request without configured registry access returns HTTP 503 with code `capability_registry_unavailable`. Use the `X-Request-ID` response header to find the corresponding structured log. Browser searches display empty, loading, denied and unavailable states. Unsaved selections clear when discovery returns a different registry snapshot.

Open **Service status** in the Composer tab to run the workspace and database probes and copy the last discovery request ID for troubleshooting. These probes report local service health. Registry access is checked through discovery.

**Service status** also shows the backend's reported integration states and correlation ID. A configured adapter does not imply that connectivity was verified. The **Dependency graph** in validation and saved revisions lets users select a capability to highlight its incoming and outgoing dependencies. The text review remains available alongside the graph.

The local status panel shows the latest recorded snapshot, last discovery HTTP outcome and browser-observed latency. It also exposes the runtime owner and version and labels BIQOS identity as disconnected. These local fields are separate from live sync telemetry and from the BIQOS catalogue and Kendra/Pravah views.

The [browser smoke test](../TESTING.md) passed in Chrome against an isolated loopback instance. It exercised loading, empty, simulated registry error, disabled and successful states, plus permission denial, graph interaction and service status. The [deployment runbook](../DEPLOYMENT.md) covers environment configuration and rollback.

The **Your draft** panel mirrors the objective and shows the next action. Capability details are read from core manifests. Draft requests specify capability IDs. The selector resolves versions and shows them in the review. The [local core validation capture](../evidence/demo/core-validation.json) verifies snapshot discovery, a valid dependency chain, a structured missing-dependency rejection and unsaved validation over HTTP.

Use this build on loopback with approved local test data. Snapshot ingestion and core routes still require BIQOS identity and server-derived authorization before staging exposure. The browser adds no permissions.

For a valid draft using the standard policy, **Save revision** creates a composition or a new revision of an explicitly chosen composition. **Saved compositions** opens a revision, compares it with another revision, reproduces it, and downloads JSON or a readable summary. The approved local demo remains unsaved. A local API smoke test verified creating two revisions, reopening revision 1, comparing version changes, reproducing matching hashes and exporting both formats.

The [joint local demo](../evidence/demo/README.md#joint-local-demo) uses Rhugved's provided snapshot and an opt-in loopback endpoint with a server-owned test policy. The [HTTP capture](../evidence/demo/approved-local-demo.json) records allowed validation, permission denial and default demo-off behavior. BIQOS staging and SSO are still blocked.

## Integration and release status

| Area | Status | Dependency and next action |
| --- | --- | --- |
| Discovery UI, API and search | Local and fixture-tested | Aryan maps the approved contract once supplied, then verifies a real scoped snapshot. |
| Capability and Runtime Registry | Blocked | Registry owner is unconfirmed. Obtain approved API/SDK, fixture manifest, version semantics, and sandbox access. |
| Selector, graph, validation and runtime configuration | Core and revision UI integrated locally | Verify the workflow in BIQOS after identity and staging access are available. |
| BIQOS/CXO identity and catalogue | Blocked | BIQOS owner provides staging access, tenant/jurisdiction rules, and the approved catalogue entry point. |
| TANTRA and TMS/GC/MDU | Blocked | Confirm approved handoff and authority inputs with Rhugved and the relevant service owners. |
| Bucket and Replay | Blocked | Evidence and replay owners supply the approved write/read interfaces and sandbox access. |
| InsightFlow and Pravah | Blocked | Confirm lifecycle event and correlation contracts with owners, including Rayyan/Alay for Pravah. |
| Niyantran Kendra | Blocked | Raj and the Composer team agree on state and evidence linkage and verify it in staging. |
| Docker packaging | Verified locally | Image built, clean SQLite startup passed, and Docker health plus HTTP liveness/readiness passed. See [Docker evidence](../evidence/demo/docker-health.json). |

The [code packet index](../code_packets/README.md) maps local work and remaining dependencies. The local HTTP smoke run uses temporary SQLite and includes no live ecosystem proof. Review the tracked development database separately from source changes before preparing a PR.

## Release gate review

Reviewed 2026-12-29. Release is blocked. The next checkpoint is the first working session after the required interfaces and staging access are supplied. Owners still need to confirm delivery dates.

| Gate | Status | Owner and evidence needed |
| --- | --- | --- |
| Core function | Local validation and revisions integrated | Live snapshot discovery and BIQOS authorization remain blocked. |
| BIQOS/CXO and discovery | Blocked | BIQOS and registry owners supply staging access and registered inventory. Aryan captures catalogue entry, scoped discovery, and denied and cross-tenant cases. |
| Niyantran and Pravah | Blocked | Raj and Rayyan/Alay verify composition status, telemetry and correlated references in their staging views. |
| TANTRA handoff | Blocked | TANTRA and Composer owners record accepted and rejected handoffs using the approved interface and validated configuration. |
| Evidence and replay | Blocked | Bucket and Replay owners provide the integration paths. Aryan captures lifecycle evidence and one verified reconstruction. |
| Production quality | Local container checks passed | Composer and ecosystem owners verify metrics, live contract tests, tenant isolation and failure recovery in staging. |
| Final handover | Not complete | Aryan adds integrated demo evidence. Rhugved approves technical acceptance, formal runtime identity and the release tag after the required gates pass. |
