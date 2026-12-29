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
