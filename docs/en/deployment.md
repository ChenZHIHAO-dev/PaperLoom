# Production deployment and version updates

[中文](../zh-CN/deployment.md) | [English](../en/deployment.md)

This guide covers the running production architecture, normal releases and maintenance. See [development](development.md) for local work. Actual addresses, SSH configuration and shared-server boundaries remain in the private local operator guide.


## Registration

Self-service sign-up is enabled by default and creates reader accounts. Set `REGISTRATION_OPEN=false` in the backend environment and recreate the backend container to close new registrations. Existing sessions and accounts continue working. The deployment-provisioned administrator retains collection and catalogue maintenance privileges. Readers can configure HTTPS-compatible model providers, with public addresses enforced when opening the connection.

## Current deployment

Docker migration completed on 2026-12-05. Docker Engine 29.1.3 and Compose 2.40.3 run one production `app`; Caddy retains host loopback `127.0.0.1:8091` for HTTPS. The image contains Python, dependencies, backend source and compiled frontend dist. It runs as UID10001 with default limits of 512 MiB, 1 CPU and 128 PIDs. The native service is retired; its source, environment, configuration, old database and unit are archived, and original paths have been removed.

SQLite uses a dedicated named volume and credentials remain outside the image. Migration checks covered 38 papers, 24 source records, original accounts/sessions, public login/export and restart persistence. Caddy and existing services retained their configuration and processes.

Normal releases use **GitHub Actions build/verification → public GHCR → anonymous server pull and container replacement**. The first end-to-end registry release is verified. The initial Docker cutover used save/load; archives are now an offline/recovery option.

| Verified release | Value |
| --- | --- |
| Image repository | `ghcr.io/chenzhihao-dev/paperloom` |
| Running version tag | `c623a98b1f2d7c9cda7561751470b4eae2c77b80691584d76de543af5a2757a6` |
| Image digest | `sha256:3fbac17d703f641f32b44cd119368e743a2ff1351ed1a8d4b1357bdbeaced918` |
| Evidence | [Successful Actions run](https://github.com/ChenZHIHAO-dev/PaperLoom/actions/runs/47519305701) · [Public package](https://github.com/ChenZHIHAO-dev/PaperLoom/pkgs/container/paperloom) |

This is the release snapshot checked on 2026-12-05. Use successful Actions summaries and the server release record for later versions. Documentation-only main commits may be newer than the running application image.

## Architecture and directories

```text
Source PR merges to main → Actions builds/verifies image → GHCR stores version
Server pulls image → Compose updates app → Caddy serves the domain

/opt/paperloom/
  README.md          server entry point and directory guide
  docker/            active production runtime
    compose.yaml     service, ports, resources and volume
    .env             image name/version, host port and resource settings
    .env.local       credentials, cookies, origins and trusted proxy
    .env.previous    previous working release parameters; no secrets
    release.json     current release/deployment record
    retain_images.py local image retention after release verification
    manage.sh        interactive sudo maintenance entry
    manage_release.py update, rollback, single backup and recovery
  legacy/            root-only archive; not used at runtime
    native-deployment.tar.gz  old source, environment, config, database and unit

Named volume: paperloom_paperloom-data
Container database: /data/paperloom.sqlite3
Consistent backup: /var/backups/paperloom/paperloom.sqlite3.before
Pre-update backup: /var/backups/paperloom/paperloom.sqlite3.pre-release
```

Compose reads `.env` for interpolation and injects `.env.local` through `env_file`. Retain server credentials rather than copying development settings. Configure `FORWARDED_ALLOW_IPS` for the verified host gateway used by Caddy; production is published only on loopback.

Docker manages image layers; pulling does not unpack source into host `/opt/paperloom/backend/`. Inside the container, backend code is `/app/backend/` and built assets are `/app/frontend/dist/`. Only the data volume mounts at `/data/`. Inspect its host location with `sudo docker volume inspect paperloom_paperloom-data`; do not edit Docker's internal storage directly.

Develop in a local Git worktree. Server operations manage runtime configuration under `docker/`, the production volume and backups. Do not develop in running containers or runtime-owned `/opt/containerd/`. Other application directories belong to their projects. Native files were removed only after a complete archive comparison. The archive contains private old configuration: directory mode700, archive mode600; exclude it from GitHub and registries.

### Where Docker, images and containers reside

Docker Engine is host system software running as `docker.service`. `/opt/paperloom/docker/` contains project configuration. The engine manages downloaded images and container state; a matching folder under the project is not how running instances are identified.

| Location / object | Purpose |
| --- | --- |
| `/opt/paperloom/docker/` | Compose and application runtime configuration |
| `/var/lib/docker/` | Current Docker data root: container metadata, logs and named volumes |
| `/var/lib/containerd/` | Image layers/snapshots used by the current containerd-backed store |
| `paperloom-app-1` | Production instance serving frontend assets and API |
| `paperloom_paperloom-data` | Independent volume mounted at container `/data/` |

The 2026-12-05 check found one running container, two images (current/previous working versions) and one volume. Local development runs separate Vite/API containers; production runs one app. Images are startup artifacts, whereas containers are runtime instances; their counts need not match.

Server maintenance uses sudo. The regular account is not in the Docker group, so direct socket access may report permission denied. If a sudo command still cannot connect, check the service. Existing project configuration does not imply that the engine is started.

```sh
sudo docker ps
sudo docker images
sudo docker system df
sudo docker info --format '{{.DockerRootDir}}'
sudo systemctl status docker --no-pager
```

Manage images, containers and volumes through Docker, rather than moving/deleting internal storage. References: [daemon storage](https://docs.docker.com/engine/daemon/) and [Linux access](https://docs.docker.com/engine/install/linux-postinstall/).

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

The configured workflow needs no manually created PAT, no repository secret named `GITHUB_TOKEN`, and no server `docker login`. Actions creates a short-lived token for each job; `packages: write` authorizes publication. It does not copy a developer's Git credentials. GitHub's `CR_PAT` examples describe optional manual command-line authentication and need not be applied here.

Pinned checkout v7 supports this repository's SHA-256 format. PR jobs only read source; main publication has package-write permission. Images exclude `.env.local`, databases, logs and Git credentials.

One-time setup: allow repository Actions to run, publish, then open Packages → paperloom and check for Public. If a newly created package is Private, its administrator selects Package settings → Change visibility → Public, then verifies an anonymous pull. This package is already Public and anonymously accessible; later versions reuse it.

## After local development

1. Finish source, dependency and necessary configuration changes on the work branch; run local checks.
2. Commit/push and merge through a PR. Continue one task on the same branch/PR.
3. Inspect `Verify and publish` in GitHub Actions. PR checks do not publish; relevant main changes build, verify and push images.
4. Obtain the full image tag/digest from the successful publish summary before updating the server.

The image repository is `ghcr.io/chenzhihao-dev/paperloom`, tagged with the full source commit. Production is built once, checked for health/frontend behavior, then that same image is pushed. Existing commit tags retain their artifacts. Documentation-only changes do not automatically publish; manual `workflow_dispatch` on main can request publication.

Source push, image publication and server replacement are separate operations. The workflow does not automatically SSH into production.

### Publish through GitHub

1. Push the work branch and create a PR targeting main. Review changes and PR verification before merging; see [development](development.md#shared-development-and-code-synchronization).
2. Open **Actions → Verify and publish**, select the main commit's run and wait for `publish` to succeed. A skipped publish job on a PR run is expected.
3. Open the successful run's **Summary** and copy Tag/Digest under `Published PaperLoom image`. Use that main run's full commit tag, not the PR branch commit or an assumed `latest`.
4. Review available versions under Packages → paperloom, then follow the server update steps. A failed workflow leaves the server on its current version.

For a deliberate build after documentation-only changes, open Actions → Verify and publish → **Run workflow**, select main and run. Re-running an already published commit retains its existing tag rather than replacing the artifact.

Manual local `docker push` is normally unnecessary: Actions builds, tests and uploads after merge. Local development `up --build` creates local images; it neither uploads to GHCR nor updates production.

## Routine server update

### Interactive maintenance entry

Run the host maintenance entry from any directory:

```sh
sudo /opt/paperloom/docker/manage.sh
```

The menu supports update, rollback, status, old-image cleanup and interrupted-operation recovery. Paste a full **successfully published main commit tag** or complete GHCR image reference and confirm with `yes`. It pulls and verifies source/revision labels before stopping app, creates one checked SQLite snapshot, rotates `.env.previous`, switches the container, checks health/homepage and removes eligible old PaperLoom images. Manual pulling is optional; `--no-pull` uses an already available, verified image.

```sh
sudo /opt/paperloom/docker/manage.sh status
sudo /opt/paperloom/docker/manage.sh update <full-commit-tag>
sudo /opt/paperloom/docker/manage.sh rollback
sudo /opt/paperloom/docker/manage.sh cleanup
```

Keep the current and previous working image; rollback swaps those roles. Selecting the running version leaves backups unchanged. Other containers, shared/unverified tags, volumes, GHCR history, Caddy and other projects remain protected. The single routine snapshot is `/var/backups/paperloom/paperloom.sqlite3.pre-release`, atomically replaced after SQLite backup and integrity checks. It contains the database, not a Docker environment. Historical migration archives/baselines are separate.

Rollback keeps the live database and new user records. Incompatible schema changes require a separate migration/snapshot-restore decision; restoring a snapshot discards later writes. Failed switches attempt to restore original application configuration without image cleanup. An interrupted `.release-transaction.json` blocks releases until `manage.sh recover` succeeds; completed transactions are removed. `.release.lock` serializes releases. A backup interrupted around replacement is recorded as requiring attribution checks.

Use host Python 3, Compose and sibling `retain_images.py`, with root ownership and sudo execution. Do not overwrite private runtime configuration when installing scripts. Run `python -m unittest discover -s deploy/tests -v` after maintenance changes. Manual steps below remain available for diagnosis and recovery.

These steps require successful publication and public package visibility. Run in the server production directory; actual SSH access is in the private guide.

### 1. Verify version and back up

Read tag/digest from Actions, record the current version and verify database compatibility. Use SQLite backup API in a maintenance window for a consistent copy, rather than copying only a WAL-mode main file. Schema migrations need separately verified forward/recovery plans.

The existing host can run this with Python 3's standard SQLite module; it installs no application dependencies:

```sh
cd /opt/paperloom/docker
sudo cp .env .env.previous
db_dir=$(sudo docker volume inspect paperloom_paperloom-data --format '{{.Mountpoint}}')
sudo install -d -m 700 /var/backups/paperloom
sudo python3 - "$db_dir/paperloom.sqlite3" /var/backups/paperloom/paperloom.sqlite3.pre-release <<'PY'
import os, pathlib, sqlite3, sys
from contextlib import closing
source, target = map(pathlib.Path, sys.argv[1:])
temporary = target.with_suffix('.tmp')
try:
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as src:
        with closing(sqlite3.connect(temporary)) as dst:
            src.backup(dst)
            assert dst.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
            assert dst.execute('PRAGMA journal_mode=DELETE').fetchone()[0] == 'delete'
    if target.exists():
        with closing(sqlite3.connect(target)) as previous:
            assert previous.execute('PRAGMA journal_mode=DELETE').fetchone()[0] == 'delete'
    temporary.chmod(0o600)
    os.replace(temporary, target)
finally:
    temporary.unlink(missing_ok=True)
PY
```

This is a point-in-time snapshot. If database restoration is necessary, stop writes in a maintenance window and verify the restore procedure; restoration discards records added after the snapshot. Image-only rollback with a compatible database retains the current production volume.

The snapshot contains SQLite business data: accounts, sessions, saved papers, notes, paper records and source state. `.before` retains the first migration snapshot; `.pre-release` is overwritten with the latest pre-release snapshot. `.env.previous` contains only prior non-secret release parameters. This does not copy the Docker engine, images or source, or accumulate another environment per release.

On 2026-12-05, each database snapshot was approximately 536 KiB. The separate native archive under `legacy/` was approximately 11 MiB. These sizes reflect current data and grow with the database. The backup command closes connections and stores a standalone snapshot; the live database remains in the production volume.

### 2. Set the release

In `/opt/paperloom/docker/`, run `sudoedit .env` and replace `APP_VERSION` with the full tag from Actions. The image repository is already GHCR, so later releases usually change only the version:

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
sudo docker compose up -d --no-build --pull never --wait --wait-timeout 90 app
sudo docker compose ps
sudo docker compose logs --tail=80 app
```

Pull downloads the image; up applies it/configuration while retaining volumes. Pull alone does not update the site. `--no-build` prohibits server builds, `--pull never` runs the explicitly downloaded artifact, and `--wait` waits for health. Investigate logs and decide on rollback if the 90-second wait fails. Restart only restarts an existing container. Routine releases do not recompile frontend assets, reinstall application dependencies/Docker or first take the whole project down.

### 4. Verify and record

Check public entry, health, login/search/saved notes/export and the actual image tag/digest. Record the deployed version. Transfer a new production Compose file when its rules change; validate/reload Caddy only when its upstream changes.

```sh
cid=$(sudo docker compose ps -q app)
sudo docker inspect "$cid" --format '{{.Config.Image}} {{.State.Health.Status}}'
image=$(sudo docker inspect "$cid" --format '{{.Config.Image}}')
sudo docker image inspect "$image" --format '{{json .RepoDigests}}'
curl --fail http://127.0.0.1:8091/api/v1/health
```

Match RepoDigests against the Actions summary. Record source commit, tag/digest, check time and rollback version. Compose does not write `release.json`; an operator/tool maintains it after checking the actual container.

### What to synchronize

| Change | GitHub | Server |
| --- | --- | --- |
| Frontend/backend/dependencies | Commit code and dependency files; Actions publishes app | Set version and pull/up; no separate dist upload |
| Dockerfile/build rules | Commit and verify; publish image | Pull/up new version |
| Production Compose rules | Commit/check compose.yaml | Review and copy into docker/, preserve secrets/volume, then up |
| Deployment credentials/source API keys/origins | Do not commit values | Maintain docker/.env.local; recreate with `up -d --no-build --force-recreate --wait app` to inject changes |
| User data | Excluded from Git/images | Retain volume and take consistent backups |
| Documentation | Commit docs | Usually no website-image update |

## First setup and migration record

Installation/data cutover is complete and is not repeated for each release. The container was validated on 18091 with copied data, then the old application was stopped and final data restored to the production volume before moving to 8091. Caddy retained its entry. After GHCR verification, the old unit/source/venv/database were consolidated into `legacy/native-deployment.tar.gz` and removed from their original locations. The current app uses only the production volume.

## Archives for recovery delivery

When registry/network access is unavailable, save the same verified image, transfer through an authenticated channel, verify SHA-256 and load it on the server. Match archive image name/tag in configuration and use `up -d --no-build --pull never --wait app`. This path does not pull or commit image archives to the source repository.

## Rollback and maintenance

Retain the previous working image and one consistent pre-release data backup. Restore `.env.previous` to `.env`, then run `sudo docker compose up -d --no-build --pull never --wait app`. Incompatible schema changes require stopping writes and restoring compatible data. Replacing an image does not restore the database. Routine rollback uses container images. Restoring the native archive is a separately planned recovery that restores original paths and reconciles current data; its archived systemd unit cannot be started directly.

Schedule Docker Engine/Compose upgrades independently from app releases. Adjust resource limits through production `.env` and up after checking shared-host capacity. Actual accounts, addresses and server-specific configuration remain in the private local operator guide.

Space maintenance retains the current/previous working images, the initial migration snapshot and the latest pre-release snapshot. Pull does not delete old images. Check running instances, rollback needs and other projects before removing specific unused images. Use `sudo docker system df` to inspect usage; do not perform global volume cleanup.

## Local image retention

| Location | Policy |
| --- | --- |
| Server | Running release plus previous stable release |
| GHCR | Historical release images, available for later pulls |
| GitHub source | Commit history for source versions |

For sequential V1/V2/V3 releases, verify V3 health and behavior, keep V3/V2 and remove local V1. Use actual running/rollback records rather than the two newest creation timestamps. Only verified old PaperLoom releases qualify. Images referenced by any container or carrying unverified aliases remain and are reported.

The [retain_images.py](../../deploy/retain_images.py) tool uses host Python 3 and Docker CLI. Copy its reviewed version into the production runtime directory at setup, and synchronize later tool changes. Application code continues through GHCR. Default execution is a preview:

```sh
cd /opt/paperloom/docker
sudo docker compose images
sudo python3 retain_images.py
```

Compose images lists images used by created project containers; an idle rollback image is normally absent. The tool reports `current`, `previous`, removable tags under `remove` and additional protections under `skipped`. See [command reference](https://docs.docker.com/reference/cli/docker/compose/images/).

After release verification and updating release.json, run within the same maintenance window:

```sh
sudo python3 retain_images.py --apply
sudo docker compose images
sudo docker system df
```

The tool checks health, actual image, current `.env`, rollback `.env.previous` and release.json image/previous_image. Mismatches or a missing rollback image stop cleanup. It rechecks container references before each explicit, non-forced local tag deletion. It does not remove containers, volumes, shared parent images or registry versions. Source labels and full commit tags identify published images; the initial unlabeled archive image is verified by its previously recorded image ID.

Apply maintains image_retention inside the existing release.json with verified identities and cleanup results. Preserve that field when updating release records. No batch of extra state files is created. The tool is an explicit final step of a successful release, not an implicit pull hook or scheduled job; do not run concurrently with another deployment.

References: [Compose pull](https://docs.docker.com/reference/cli/docker/compose/pull/), [Compose up](https://docs.docker.com/reference/cli/docker/compose/up/), [GHCR authentication](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry), [package visibility](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility).

## Conference refresh runtime

Date sources are checked every 24 hours by default; refreshing the visible list does not force network access. `DEADLINES_AUTO_REFRESH=false` pauses automatic checks while saved snapshots remain available. Administrators can request a check through `POST /api/v1/deadlines/refresh`, protected by concurrency reservation and a one-minute cooldown. The derived `deadlines-cache.json` lives beside SQLite in the persistent named volume, contains no bookmarks/notes and can be rebuilt from registered sources. No separate cron service or reverse-proxy change is needed.

## Analysis runtime configuration

My → Paper analysis & tasks is the configuration entry for each user's model connection, key, daily allowance and automatic switch. The persistent database is the only runtime source for these settings. Saving applies immediately without editing environment files, recreating the container or enabling automation. The one-request narrative engine generates both languages from complete body text, falling back only when body acquisition fails to a complete acquired abstract; it does not use the retired strict execution path.

New accounts have blank URL/model/key, automatic analysis off, daily allowance 20, timeout 900 seconds, streaming on, unspecified thinking, `json_object` mode and no output cap. The optional output-cap field defaults to `max_completion_tokens`; the model proxy is blank. Both advanced settings belong to the personal UI, and model requests do not inherit system proxies. See [development](development.md#ana-01-model-configuration) for use and controlled single-paper checks.

Fresh deployments need no model migration. For an existing installation with old model environment settings, use this explicit one-time procedure:

1. Prepare the new source/image containing `config_migration`, retain the old environment values and original persistent volume, and run the service with that version. The upgrade tool needs an already initialized database; application startup does not migrate model settings or start paid analysis.
2. In the production Compose directory, preview the count-only plan:

   ```sh
   sudo docker compose exec -T app python -m app.analysis.config_migration
   ```

3. Apply explicitly with a new, private recovery filename; an existing file is never overwritten:

   ```sh
   sudo docker compose exec -T app python -m app.analysis.config_migration --apply --backup /data/analysis-config-before.sqlite3
   ```

4. After success, remove all `ANALYSIS_*` entries from the private `.env.local`. Keep administrator, database, deployment, source-provider and conference settings. Recreate the app runtime while retaining its volume:

   ```sh
   sudo docker compose up -d --no-deps --no-build --force-recreate --wait app
   ```

The migration preserves explicit personal values, cleared keys, switches, existing results and actual call ledgers. Only the original administrator may inherit their own old connection/key/proxy during this one-time operation; other accounts do not receive those credentials. A closed personal switch is not enabled. Only changed profiles receive a new revision; repeating an unchanged migration does not rewrite them. Invalid settings return a fixed error without exposing their values. The tool creates no users/tasks or network calls. Remove retired variables after successful migration because the runtime no longer reads them.

For mounted-source development, use the corresponding `backend` commands in [development](development.md#upgrade-from-model-environment-configuration); standalone Compose uses `docker-compose`. Normal personal UI edits remain hot and need none of these deployment steps.

## Personal model settings

Each account, including administrators, manages only its own settings, tasks and usage. Personal automation is independent of collection/publication schedules; confirmed manual tasks can run while it is off. API saves preserve that switch. Allowance edits do not erase recorded spend, and historical successes/failures remain readable without restoring retired executors.

Keep the database, SQLite sidecars and backups private: they include personal provider credentials, notes and sessions. Do not put model keys or private proxy credentials in source, images, browser storage or deployment examples. Configuration GET exposes only key presence. Deploying application code or increasing allowance does not itself authorize a paid API trial.
