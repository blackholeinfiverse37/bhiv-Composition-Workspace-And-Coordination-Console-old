# Deployment

The [Dockerfile](../../composition-workspace/Dockerfile) runs Uvicorn as a non-root user with a persistent SQLite volume. The [startup guide](../../README.md) covers local and Docker commands. For a Docker rollback, run the previous tested image against a compatible backup of the volume.
