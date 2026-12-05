# Production deployment and version updates

[中文](../zh-CN/deployment.md) | [English](../en/deployment.md)

This guide covers the running production architecture, normal releases and maintenance. See [development](development.md) for local work. Actual addresses, SSH configuration and shared-server boundaries remain in the private local operator guide.

## Current deployment

Docker migration completed on 2026-12-05. Docker Engine 29.1.3 and Compose 2.40.3 run one production `app`; Caddy retains host loopback `127.0.0.1:8091` for HTTPS. The image contains Python, dependencies, backend source and compiled frontend dist. It runs as UID10001 with default limits of 512 MiB, 1 CPU and 128 PIDs. The old systemd unit is stopped/disabled and retained for fallback.

SQLite uses a dedicated named volume and credentials remain outside the image. Migration checks covered 38 papers, 24 source records, original accounts/sessions, public login/export and restart persistence. Caddy and existing services retained their configuration and processes.

The first cutover used an already verified save/load archive to validate containers/data before adding registry authentication/distribution. **Public GHCR and GitHub Actions** are the chosen normal release channel. See [progress](progress.md) for first-publication/public-access status; workflow files alone do not prove publication succeeded.

## Architecture and directories

```text
Source PR merges to main → Actions builds/verifies image → GHCR stores version
Server pulls image → Compose updates app → Caddy serves the domain

/opt/paperloom/docker/
  compose.yaml       service, ports, resources and volume
  .env               image name, release version, host port and resource settings
  .env.local         credentials, cookies, origins and trusted proxy
  release.json       current release/deployment record

Named volume: paperloom_paperloom-data
Container database: /data/paperloom.sqlite3
Consistent backup: /var/backups/paperloom/paperloom.sqlite3.before
```

Compose reads `.env` for interpolation and injects `.env.local` through `env_file`. Retain server credentials rather than copying development settings. Configure `FORWARDED_ALLOW_IPS` for the verified host gateway used by Caddy; production is published only on loopback.

## Why GHCR

Docker Hub and GHCR both store images; running Docker does not require Docker Hub. GHCR integrates with the existing repository and Actions, supports short-lived workflow authentication and allows anonymous public pulls. This reduces separate account/server credential management and links commits, tags and digests.

Archives remain useful for bootstrap, offline delivery and recovery. Normal shared releases use registry versions. Git does not synchronize containers, databases or credentials, and image archives are not committed to source.

## Authentication

| Operation | Authentication |
| --- | --- |
| Git commits/PRs | Existing GitHub login |
| Actions GHCR publication | Automatic `GITHUB_TOKEN`; publish job has `packages: write` |
| Server public pull | Anonymous, without a GitHub token |
| First package visibility change | GitHub package-administrator login; public source does not automatically make the package public |
| Optional manual local push | Separate package-write authentication; not the normal workflow |

Pinned checkout v7 supports this repository's SHA-256 format. PR jobs only read source; main publication has package-write permission. Images exclude `.env.local`, databases, logs and Git credentials.

## After local development

1. Finish source, dependency and necessary configuration changes on the work branch; run local checks.
2. Commit/push and merge through a PR. Continue one task on the same branch/PR.
3. Inspect `Verify and publish` in GitHub Actions. PR checks do not publish; relevant main changes build, verify and push images.
4. Obtain the full image tag/digest from the successful publish summary before updating the server.

The image repository is `ghcr.io/chenzhihao-dev/paperloom`, tagged with the full source commit. Production is built once, checked for health/frontend behavior, then that same image is pushed. Existing commit tags retain their artifacts. Documentation-only changes do not automatically publish; manual `workflow_dispatch` on main can request publication.

Source push, image publication and server replacement are separate operations. The workflow does not automatically SSH into production.

## Routine server update

These steps require successful publication and public package visibility. Run in the server production directory; actual SSH access is in the private guide.

### 1. Verify version and back up

Read tag/digest from Actions, record the current version and verify database compatibility. Use SQLite backup API in a maintenance window for a consistent copy, rather than copying only a WAL-mode main file. Schema migrations need separately verified forward/recovery plans.

### 2. Set the release

When moving from archives to GHCR, set the image repository in `.env`; later releases usually change only `APP_VERSION`:

```dotenv
PAPERLOOM_IMAGE=ghcr.io/chenzhihao-dev/paperloom
APP_VERSION=the-actually-published-full-commit
APP_PORT=8091
APP_MEMORY_LIMIT=512m
APP_CPUS=1.0
```

Replace the example version with an actual published tag. Retain `.env.local` and the production volume.

### 3. Pull and replace

```sh
cd /opt/paperloom/docker
sudo docker compose config --quiet
sudo docker compose pull app
sudo docker compose up -d --no-build --wait app
sudo docker compose ps
sudo docker compose logs --tail=80 app
```

Pull downloads the image; up applies it/configuration while retaining mounted volumes. Pull alone does not update the running site. Restart only restarts an existing container. Routine releases do not recompile frontend assets on the server, reinstall application dependencies/Docker or first take the whole project down.

### 4. Verify and record

Check public entry, health, login/search/saved notes/export and the actual image tag/digest. Record the deployed version. Transfer a new production Compose file when its rules change; validate/reload Caddy only when its upstream changes.

## First setup and migration record

Installation/data cutover is complete and is not repeated for each release. The container was validated on 18091 with copied data, then the old application was stopped and final data restored to the production volume before moving to 8091. Caddy retained its entry. The old unit/source/venv/database remain temporarily for confirmed fallback; the current app uses the production volume.

## Archives for recovery delivery

When registry/network access is unavailable, save the same verified image, transfer through an authenticated channel, verify SHA-256 and load it on the server. Match archive image name/tag in configuration and use `up -d --no-build --pull never --wait app`. This path does not pull or commit image archives to the source repository.

## Rollback and maintenance

Retain the previous working image and one consistent pre-release data backup. Restore the previous version and run up; incompatible schema changes require stopping writes and restoring compatible data. Replacing an image does not restore the database. Native systemd is a migration fallback only; stop the container using 8091 and confirm the data source before enabling it.

Schedule Docker Engine/Compose upgrades independently from app releases. Adjust resource limits through production `.env` and up after checking shared-host capacity. Actual accounts, addresses and backup commands remain in the private local operator guide.

References: [Compose pull](https://docs.docker.com/reference/cli/docker/compose/pull/), [Compose up](https://docs.docker.com/reference/cli/docker/compose/up/), [GHCR authentication](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry), [package visibility](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility).
