# Agent Composer review packet

Scope is Aryan's local implementation, integration preparation, testing and deployment handover against baseline `672668b`. The repository starts as a FastAPI and SQLite coordination workspace. The Composer tab shares its static shell. Discovery reads a versioned snapshot supplied by the authorized registry dependency. The browser can assemble a temporary objective and capability selection from one snapshot.

## Run and review

1. Follow the [startup guide](../README.md). Start from `composition-workspace`.
2. Open the workspace and select **Composer**. Enter an objective and search. In the default standalone environment, the registry-unavailable message is expected.
3. Run `python -B -m pytest -q --disable-warnings` from `composition-workspace`. The current result is 36 passed. The suite covers discovery ordering, filters, empty results, optional capability details, unavailable access, database failure and request ID correlation.
4. Run `node --check static/app.js` from the same directory. See the [demo guide](../evidence/demo/README.md) for local HTTP proof and its scope.

## Entry points

| Entry point | Behavior |
| --- | --- |
| `GET /` | Serves the workspace with the Composer tab. |
| `GET /api/composer/capabilities?query=report&status=active` | Accepts optional query, owner, layer and status filters. Returns the snapshot ID and matching summaries when an authorized snapshot is supplied. |
| `GET /healthz` | Returns process liveness. |
| `GET /readyz` | Returns database readiness or a structured 503 response. |

A discovery request without configured registry access returns HTTP 503 with code `capability_registry_unavailable`. Use the `X-Request-ID` response header to find the corresponding structured log. Browser searches display empty, loading, denied and unavailable states. Unsaved selections clear when discovery returns a different registry snapshot.

Open **Service status** in the Composer tab to run the workspace and database probes and copy the last discovery request ID for troubleshooting. These probes report local service health. Registry access is checked through discovery.

The **Your draft** panel mirrors the objective and shows the next action. Use **View capability details** to inspect available inputs, outputs, dependencies, authority limits and health. Contract fields are optional until mapped from an approved source. Missing fields are shown as unavailable, and empty declarations are shown as none declared.

## Integration and release status

| Area | Status | Dependency and next action |
| --- | --- | --- |
| Discovery UI, API and search | Local and fixture-tested | Aryan maps the approved contract once supplied, then verifies a real scoped snapshot. |
| Capability and Runtime Registry | Blocked | Registry owner is unconfirmed. Obtain approved API/SDK, fixture manifest, version semantics, and sandbox access. |
| Selector, graph, validation and runtime configuration | Pending Rhugved | Agree on the engine contract and wire UI and API once the engine is reviewable. |
| BIQOS/CXO identity and catalogue | Blocked | BIQOS owner provides staging access, tenant/jurisdiction rules, and the approved catalogue entry point. |
| TANTRA and TMS/GC/MDU | Blocked | Confirm approved handoff and authority inputs with Rhugved and the relevant service owners. |
| Bucket and Replay | Blocked | Evidence and replay owners supply the approved write/read interfaces and sandbox access. |
| InsightFlow and Pravah | Blocked | Confirm lifecycle event and correlation contracts with owners, including Rayyan/Alay for Pravah. |
| Niyantran Kendra | Blocked | Raj and the Composer team agree on state and evidence linkage and verify it in staging. |
| Docker packaging | Written, build unverified | Docker daemon was unavailable. Build, start and verify the image on a Docker-enabled host. |

The [code packet index](../code_packets/README.md) maps local work and remaining dependencies. The local HTTP smoke run uses temporary SQLite and includes no live ecosystem proof. Review the tracked development database separately from source changes before preparing a PR.

## Release gate review

Reviewed 2026-12-29. Release is blocked. The next checkpoint is the first working session after the required interfaces and staging access are supplied. Owners still need to confirm delivery dates.

| Gate | Status | Owner and evidence needed |
| --- | --- | --- |
| Core function | Not complete | Rhugved supplies the selector, graph, compatibility and configuration contracts and tests. Aryan connects the UI and verifies validation, save/reopen, revision comparison and export. |
| BIQOS/CXO and discovery | Blocked | BIQOS and registry owners supply staging access and registered inventory. Aryan captures catalogue entry, scoped discovery, and denied and cross-tenant cases. |
| Niyantran and Pravah | Blocked | Raj and Rayyan/Alay verify composition status, telemetry and correlated references in their staging views. |
| TANTRA handoff | Blocked | TANTRA and Composer owners record accepted and rejected handoffs using the approved interface and validated configuration. |
| Evidence and replay | Blocked | Bucket and Replay owners provide the integration paths. Aryan captures lifecycle evidence and one verified reconstruction. |
| Production quality | Not complete | Aryan verifies the container on a Docker-enabled host. Composer and ecosystem owners verify metrics, live contract tests, tenant isolation and failure recovery in staging. |
| Final handover | Not complete | Aryan adds integrated demo evidence. Rhugved approves technical acceptance, formal runtime identity and the release tag after the required gates pass. |
