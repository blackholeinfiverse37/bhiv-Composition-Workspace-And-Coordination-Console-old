# Local Composer demo

Start the app using the [startup guide](../../README.md). Use a disposable local database for a clean run. Open the Composer tab and submit a capability search. In the standalone environment, the expected result is a registry-unavailable message.

Use these commands against the running instance. Adjust the port to match startup.

```powershell
curl.exe -i http://127.0.0.1:8001/healthz
curl.exe -i http://127.0.0.1:8001/readyz
curl.exe -i http://127.0.0.1:8001/api/composer/capabilities
```

The [local HTTP capture](local-smoke.json) records workspace HTML availability, both probes, and the unavailable registry response. Each captured response has a matching request log. To verify the successful discovery path with sample data, run `python -B -m pytest -q tests/test_capability_discovery.py` from `composition-workspace`. The fixture tests exercise filtered results, version ordering, empty search, and the unavailable response.

The release demo still requires the official BIQOS environment, live registered capabilities, engine validation and reproducibility, TANTRA response, Bucket/Replay references, and correlated Kendra and Pravah views.

## Joint local demo

From `composition-workspace`, start an isolated loopback instance. Use a fresh PowerShell session for these settings.

```powershell
$demoDatabase = [System.IO.Path]::GetTempFileName().Replace('\', '/')
$env:COMPOSER_DATABASE_URL = "sqlite:///$demoDatabase"
$env:COMPOSER_LOCAL_DEMO = '1'
python -B -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --no-proxy-headers --no-access-log
```

1. Open http://127.0.0.1:8001 and select `snap-demo-2026-01`.
2. Enter **Write a research report**, search for **Document Writer**, add it and choose **Validate draft**. Expand **Dependency order** to see Vector Retriever, Core Analyzer and Document Writer in that order.
3. Select **Simulate missing permissions** and validate again. **Validation issues** shows the denied permissions.

The loopback demo endpoint fixes the actor and policy on the server and never saves a composition. The demo is opt-in and for direct, local connections only. BIQOS staging needs verified identity and server-side policy derivation. See the [approved local demo capture](approved-local-demo.json) for both cases and request IDs.

The [local Docker check](docker-health.json) records a clean container startup, a healthy Docker probe, the HTTP liveness and readiness responses, and delivery of the graph asset.
