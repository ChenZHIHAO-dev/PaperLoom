# Deployment and versioned releases

[中文](../zh-CN/deployment.md) | [English](../en/deployment.md)

This guide covers first server setup, routine releases, image delivery and rollback. See [development](development.md) for local work. Actual addresses, SSH access and shared-server boundaries remain in the private local operator guide.

## Current state and target

As of 2026-12-05, systemd still starts host-venv Uvicorn using backend source and frontend `dist/`; Caddy forwards to `127.0.0.1:8091`. Docker is not installed on the server and the first cutover has not occurred. Production images have been verified locally. Registry publication is not configured, so project images cannot currently be pulled.

The target uses `compose.dev.yaml` for development and `compose.yaml` for production, with versioned GHCR images for routine releases. Before registry setup, save/load can transfer the same artifact. Git pushes do not publish images or deploy the site; no automated release workflow exists yet.

```text
GitHub source → build/verify app image → registry → server pull → Compose replacement
Browser → Caddy/HTTPS → host loopback 8091 → app container → production volume
```

## Objects and synchronization tools

| Object | Distribution or maintenance | Routine release behavior |
| --- | --- | --- |
| Source, dependencies, Dockerfile and Compose | Git commits, PRs and merges | Source changes enter Git |
| Application image | Registry push/pull or archive save/load | New image for each release |
| Production container | Compose creates/replaces it from image/configuration | Replaced for a release |
| Docker Engine/Compose software | Server package maintenance | Separate maintenance, not reinstallation for each code release |
| Database/private settings | Production volume, environment files and backups | Retained; migrations/config changes are managed separately |

`docker compose pull app` downloads the configured image without replacing a running container. `up -d --no-build --wait app` then starts/replaces the application using the image/configuration. `restart` only restarts an existing container and does not release a new image.

## Production files and configuration

The `app` target contains Python, installed backend dependencies, backend source and compiled frontend `dist/`. Node is used during the build; production does not run the port-5173 development service or mount development source.

Planned server runtime layout; this directory is not a claim that migration has occurred:

```text
/opt/paperloom/docker/
  compose.yaml       production configuration for the released source
  .env               image name, version and host port
  .env.local         credentials, cookies, allowed origins and trusted proxy

Docker named volume: paperloom_paperloom-data
Container database: /data/paperloom.sqlite3
```

Compose reads `.env` for interpolation. Example after GHCR setup:

```dotenv
PAPERLOOM_IMAGE=ghcr.io/chenzhihao-dev/paperloom
APP_VERSION=0123456789ab
APP_PORT=8091
```

Replace the example version with a published commit tag. `.env.local` is injected through `env_file`; set credentials, `COOKIE_SECURE=true` and `ALLOWED_ORIGINS` for the real HTTPS domain. Compose sets the database to `/data/paperloom.sqlite3`. Private configuration/data stay outside Git and images.

Host Caddy usually reaches bridge containers through the network gateway. After creating the production network, verify its gateway and set the actual trusted address in `FORWARDED_ALLOW_IPS`, then start/update the container. The production command enables `--proxy-headers`; publish the app only on host loopback.

## First server setup and cutover

This is a one-time operation coordinated with shared-server maintenance:

1. Inspect OS/resources/ports, existing services and proxy configuration; record application/data state.
2. Install compatible Docker Engine and Compose. The current Ubuntu simulation adds only Docker, Compose, containerd and runc, with no upgrades/removals; installation has not run.
3. Prepare runtime files and private configuration. Obtain the image through pull or load rather than reinstalling project Python dependencies on the host.
4. Verify on separate loopback port 18091. Use SQLite backup API for a consistent copy, restore it to an independent production volume, and assign files to UID/GID 10001. Original and validation applications use separate databases.
5. Verify HTTPS proxy headers, accounts, papers, saved notes, export and source records against the actual pre-cutover snapshot.
6. Stop writes and the original PaperLoom service, take a final consistent backup, stop validation, restore final data, change the published port to 8091 and start production.
7. Retain Caddy's original `127.0.0.1:8091` upstream, check public and existing sites, then disable the old unit's boot startup. Retain its unit/source/venv and one pre-cutover backup for rollback.

Docker runs containers and `restart: unless-stopped` controls application restart. Existing projects, shared Caddy and certificates retain their configuration. Validate/reload the proxy only when its upstream actually changes.

## Build and publish an image

This is the standard manual workflow after registry setup, not implemented CI. The GHCR path is planned; configure package permissions/visibility before publication. Private packages need server read access; public packages support anonymous pulls. Manage credentials through Docker login rather than scripts or Git.

### 1. Build from a committed revision

Merge/pull main, confirm source is committed and run relevant checks. PowerShell:

```powershell
git status --short
$paperloomVersion = (git rev-parse --short=12 HEAD).Trim()
$paperloomImage = 'ghcr.io/chenzhihao-dev/paperloom'
docker build --platform linux/amd64 --target app -t "${paperloomImage}:${paperloomVersion}" .
```

Use the commit as the release tag and record the full commit, image ID, platform and checks. Do not overwrite a published tag. The current server uses `linux/amd64`.

### 2. Verify the same image

Use a separate local port and Compose project, preserving the development API on 8091:

```powershell
$env:PAPERLOOM_IMAGE = $paperloomImage
$env:APP_VERSION = $paperloomVersion
$env:APP_PORT = '18091'
docker compose -p paperloom-release-check up -d --no-build --pull never --wait
docker compose -p paperloom-release-check ps
```

Check `http://127.0.0.1:18091`, health, login, search, saved notes and export. Use local configuration and a separate volume, without production data. Finish with:

```powershell
docker compose -p paperloom-release-check down
Remove-Item Env:PAPERLOOM_IMAGE,Env:APP_VERSION,Env:APP_PORT
```

### 3. Push the verified artifact

```powershell
docker login ghcr.io
docker push "${paperloomImage}:${paperloomVersion}"
```

Use credentials with package publication permission. Record the returned digest and deploy the same version. Testing/build/push may move into CI later; the current procedure is manual.

## Routine server update

These steps assume first cutover is complete and the image has been published.

1. Read the release tag/digest and verify migration/rollback compatibility for schema changes.
2. Take a consistent backup and record the current version. Update `.env` `APP_VERSION`; retain `PAPERLOOM_IMAGE` when the repository is unchanged.
3. In the server runtime directory:

```sh
sudo docker compose config --quiet
sudo docker compose pull app
sudo docker compose up -d --no-build --wait app
sudo docker compose ps
sudo docker compose logs --tail=80 app
```

4. Check public access, health, login/search/saved notes/export and record the deployed version. Replacements retain the production data volume.

Routine releases do not replace source using server `git pull`, rebuild images there or reinstall Docker. Transfer `compose.yaml` only when production rules change; maintain private settings separately. Use up directly rather than taking the whole project down first.

## Without a registry: save/load

Archive transfer replaces push/pull while retaining the verified artifact. Reuse the built image name/version in PowerShell; ensure ignored `.local/delivery/` exists:

```powershell
docker image save --output .local/delivery/paperloom-production-linux-amd64.tar "${paperloomImage}:${paperloomVersion}"
Get-FileHash .local/delivery/paperloom-production-linux-amd64.tar -Algorithm SHA256
```

Transfer through an authenticated channel and verify the checksum before loading:

```sh
sudo docker image load --input paperloom-production-linux-amd64.tar
sudo docker compose up -d --no-build --pull never --wait app
```

Runtime `.env` must match the archive's image name/tag; this path does not pull. Use the delivery manifest for an existing candidate's actual tag. An image not pushed to a registry is not available there. Source commits, artifact delivery and container replacement are separate steps.

## Rollback and maintenance

Restore the previous `APP_VERSION`, obtain its image and run up. Schema changes require stopping writes and restoring a compatible consistent backup; replacing the image does not restore database state. Failed first cutover stops the new container and restores the original systemd service on 8091.

Use SQLite backup API rather than copying only a WAL-mode main file. Keep current/previous working versions and one recoverable backup, then clean other images under a retention policy. Schedule Docker Engine/Compose upgrades separately from application-image updates and data backups.

References: [Compose pull](https://docs.docker.com/reference/cli/docker/compose/pull/), [Compose up](https://docs.docker.com/reference/cli/docker/compose/up/), [GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry), [image save](https://docs.docker.com/reference/cli/docker/image/save/), [image load](https://docs.docker.com/reference/cli/docker/image/load/).
