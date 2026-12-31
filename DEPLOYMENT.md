# Composer deployment and rollback

## Configure and verify

Use [.env.example](.env.example) as the deployment configuration template. For Docker, retain the SQLite volume path and set the registry URL and token through approved configuration. Keep local demo mode disabled outside loopback testing. The app needs verified BIQOS identity and server-owned policy before staging exposure.

Use a unique release tag for each build and retain the previous tested image. Docker loads the variables when started with `--env-file`. Keep the actual environment file outside source control.

```powershell
$image = 'bhiv-composer:release-2026-01'
$config = 'C:\composer-config\release.env'
docker build -t $image ./composition-workspace
docker run -d --name bhiv-composer -p 127.0.0.1:8001:8000 --env-file $config -v bhiv-composer-data:/data $image
Invoke-RestMethod http://127.0.0.1:8001/healthz
Invoke-RestMethod http://127.0.0.1:8001/readyz
docker inspect --format '{{.State.Health.Status}}' bhiv-composer
```

Record the image digest, configuration revision, readiness result, and a known composition retrieval before opening traffic. The [local Docker evidence](evidence/demo/docker-health.json) documents a verified local startup.

## Roll back a release

1. Stop new writes. Record the running image and configuration revision. Before upgrading, stop the container and take a consistent backup of the SQLite database and its volume.
2. If startup, readiness, or the known composition check fails after upgrade, remove the failed instance from traffic and stop it. Keep its database volume for diagnosis.
3. Start the previous verified image with its matching configuration and a compatible database. If the failed release changed the database schema or contents incompatibly, restore the pre-upgrade backup into a new volume and point the prior image there. Keep both volumes until recovery is confirmed.
4. Verify Docker health, `/healthz`, `/readyz`, and retrieval of a known saved revision. Restore traffic only after the checks pass. Record the restored image, volume, and request IDs.

With a validated recovery volume and the prior image available:

```powershell
docker stop bhiv-composer
docker rename bhiv-composer bhiv-composer-failed
$priorImage = 'bhiv-composer:previous-tested-release'
$priorConfig = 'C:\composer-config\previous.env'
$recoveryVolume = 'bhiv-composer-recovery'
docker run -d --name bhiv-composer -p 127.0.0.1:8001:8000 --env-file $priorConfig -v "${recoveryVolume}:/data" $priorImage
Invoke-RestMethod http://127.0.0.1:8001/readyz
```
