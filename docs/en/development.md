# Development and collaboration

[中文](../zh-CN/development.md) | [English](../en/development.md)

The team default is **edit the Git worktree on the host with VS Code/Codex, run frontend/backend dependencies in Docker Compose, and use mounted source for reload**. Do not hand-edit files inside a container. Native Node/Python remains an optional debugging path; validate changes in containers and a production build before merging.

Start with [handoff](handoff.md), [progress](progress.md) and the nearest `AGENTS.md`. See [architecture](architecture.md) for boundaries and the [technical plan](technical-plan.md) for core work.

## Source, images and containers

The Dockerfile records Node/Python and dependency installation, then copies application files to build images. A container is a running instance created from an image. Development also mounts host source into containers: processes read the mounted files, and Vite/Uvicorn reload after edits.

Development and production share this Dockerfile and dependency files but select different targets. Development uses `web-dev`/`api-dev` for reload/testing tools; production uses `app` for the backend runtime and compiled frontend. Production now obtains its application environment from the image. GitHub Actions builds/verifies production images and publishes to public GHCR; the server updates through anonymous pull/up. See progress for actual state.

| Content | Current location | How changes apply |
| --- | --- | --- |
| UI and backend source | Host Git worktree mounted into development containers | Save mounted source to trigger reload |
| Node, Python and installed dependencies | Development images | Rebuild after dependency-file or Dockerfile changes |
| Account, port and other runtime settings | Local `.env.local` and Compose environment | Run Compose up again to apply changed configuration |
| Development database | Docker `dev-data` named volume | Writes persist; ordinary `down` retains it |

Editing one backend function updates mounted `backend/app/` directly. Adding a Python dependency requires updating `backend/requirements.txt`, then building the image to install it. The host Python version does not select the container Python version. `down` stops/removes containers and the project network; it does not save source, update images, commit Git changes or deploy production.

## First start

Install Git, a running Linux-container Docker engine and Docker Compose. On Windows, open Docker Desktop and confirm that `docker version` shows both Client and Server; complete engine startup if only Client appears. Run these commands in a host terminal from the repository directory:

```sh
git clone https://github.com/ChenZHIHAO-dev/PaperLoom.git
cd PaperLoom
```

Copy configuration in PowerShell:

```powershell
Copy-Item .env.example .env.local
```

Use `cp .env.example .env.local` in a POSIX shell. Copy only when configuration is missing; retain existing files. Set local administrator credentials in `.env.local`, then start:

```sh
docker compose -f compose.dev.yaml config --quiet
docker compose -f compose.dev.yaml up --build -d --wait
docker compose -f compose.dev.yaml ps
```

Open **http://127.0.0.1:5173**. The backend/OpenAPI is **http://127.0.0.1:8091/docs**. Registration is closed; sign in with the configured administrator. Each developer keeps a private environment file and local data volume. Real configuration stays out of Git.

`config --quiet` only parses/validates configuration, is silent on success, and may succeed while the engine is stopped. `--build` builds images before startup using available cache; `-d` leaves containers running in the background; `--wait` waits for backend health and frontend running state, rather than full functional acceptance. Without `-d`, `up --build` streams logs in the foreground and Ctrl+C stops services.

Use the complete `up --build -d --wait` command as the everyday team default. Omitting `--build` after changes only to mounted source is an optional startup optimization. Retain it for dependency changes or when unsure. While running, save mounted source without invoking up for every edit.

## Environment construction and version consistency

1. Check out the agreed branch/revision, including the Dockerfile, `compose.dev.yaml`, `frontend/package-lock.json` and backend requirements. Coordinate the version used for integration.
2. Start a Linux-container engine on the host, create local `.env.local` configuration and run the complete command above. The Dockerfile installs Node 22, Python 3.12 and dependencies; Compose specifies services, ports, mounts and the database volume.
3. Check `ps`, health and the actual page, then run relevant tests. Accounts, data and host ports can differ between developers.

npm uses the lockfile with `npm ci`; direct backend dependencies have fixed versions. Base images still use mutable `node:22-alpine` and `python:3.12-slim` tags, and Python transitive dependencies are not fully locked, so the same recipe does not yet guarantee byte-identical outputs. Strict consistency requires base digests and a complete dependency lock, or distribution of a verified image with the same platform/digest. GitHub currently distributes recipes; no PaperLoom development image is published to a registry.

## Editing, reload and dependencies

| Action | Procedure |
| --- | --- |
| Change UI, styles or backend behavior | Edit the host Git worktree; Vite/Uvicorn reload mounted source |
| Change Python/npm dependencies, lockfiles, Dockerfile or unmounted image files | Update files and run `docker compose -f compose.dev.yaml up --build -d --wait` |
| Inspect services | `docker compose -f compose.dev.yaml ps` |
| Read logs | `docker compose -f compose.dev.yaml logs --tail=60 backend frontend` |
| Stop development | `docker compose -f compose.dev.yaml down`; the data volume remains |

Development has two services: Node 22 Vite and Python 3.12 API. Vite reaches `http://backend:8091`. Source is mounted read-only inside containers while remaining editable on the host; host `node_modules`/`.venv` cannot replace container dependencies. `API_PROXY_TARGET` configures only the Vite server.

Frontend requests live in `frontend/src/features/*/api.ts`. Keep route/Pydantic contracts aligned with `frontend/src/shared/types.ts`. Agree on fields, nulls, access and failure behavior before separate implementations.

Git shares source, build recipes and documents. Production runs the image through Compose; source commits and server releases are separate operations described in [deployment](deployment.md). Development mounts host source; the production `app` image copies versioned backend files and frontend `dist/`, with no development-source mount in production Compose.

References: [Compose up options](https://docs.docker.com/reference/cli/docker/compose/up/), [bind mounts](https://docs.docker.com/engine/storage/bind-mounts/), [build cache and version pinning](https://docs.docker.com/build/building/best-practices/).

## Module boundaries

```text
frontend/src/features/   auth / discover / search / paper / library / settings / deadlines
frontend/src/shared/     transport, types, icons, dialogs and stable primitives
backend/app/             auth / papers / feed / search / library / topics / deadlines / sources / export
docs/zh-CN, docs/en/      paired shared documents
docs/progress.json       single status, task and milestone source
tools/render_progress.py progress-view generator
```

Each feature owns its forms, validation, state, requests and CSS. Share stable infrastructure only. The entry composes routes/layout; similar appearance does not require shared business logic. Backend reading order and file mapping are in [handoff](handoff.md).

## Checks and integration

```sh
docker compose -f compose.dev.yaml exec backend python -m pytest -q -p no:cacheprovider
docker compose -f compose.dev.yaml exec frontend npm run build
```

Exercise the changed real flow: login/logout, search, detail, saved papers, note refresh, export and source success/failure/duplicates/version protection. UI changes cover desktop/mobile, language/theme, long titles, empty results, keyboard and the scroll dock. See [progress](progress.md) for the latest verified backend test results; add tests that distinguish wrong behavior for new features.

Production validation uses one image, rather than the Vite development server. Development binds API port 8091 by default; choose another `APP_PORT` for side-by-side production checks, using the production configuration's separate data volume:

```powershell
$env:APP_PORT='18091'
$env:APP_VERSION='local'
docker compose build app
docker compose up -d --no-build --wait
```

In POSIX shells use `export APP_PORT=18091` and `export APP_VERSION=local`. Check health and the main flow, then run `docker compose down`. Start `compose.dev.yaml` for development and `compose.yaml` for production separately.

## Shared development and code synchronization

Git distributes source and build configuration; each host constructs its own development environment. Keep `.env.local` and development data volumes separate for each workspace. Databases and running containers are not Git artifacts.

| Object | Storage or synchronization |
| --- | --- |
| Source, dependency files, Dockerfile, Compose and shared docs | Git commits and PRs |
| Built production image | Registry push/pull or archive save/load |
| Development containers | Started locally from development configuration |
| Production containers | Started and updated on the server |
| Credentials, databases and logs | Managed separately in each runtime environment |

### Branch count and PRs

Keep main plus active work branches, without additional permanent develop, staging or release branches. Use one branch per parallel task. Continue committing the same task to its existing branch; pushes update its existing PR rather than requiring a new branch for every commit.

Two concurrent tasks normally require main plus two work branches. After merging a task PR, merged branches may be removed and new tasks start from current main. Reusing a retained work branch requires synchronizing origin/main and checking that the next PR contains only the current change. Code merging and production release are separate operations.

### Two-developer example

This example has developer A improve search while developer B adds a paper source, with peer review in both directions. It does not assert that these example features are implemented.

| Stage | Developer A | Developer B | GitHub / server |
| --- | --- | --- | --- |
| Prepare | Create `feat/paper-search` from current main | Create `feat/source-sync` from current main | Main contains integrated work |
| Develop | Edit search in local Docker; verify API/UI | Implement the source locally; verify failures/duplicates | Configuration and volumes remain local |
| Submit | Push search and open a PR targeting main | Continue source work; review search PR | Relevant PR checks build/verify without GHCR publication |
| Revise | Address feedback on the original branch | Check diff/tests/behavior, then approve when ready | Push updates the same PR; approval records review only |
| Merge | Merge after review and relevant checks | Merge current main into source branch; resolve/retest | Relevant main changes trigger production publication |
| Reverse review | Review the source PR | Verify source work, push and open PR | The same check/review/merge cycle applies |
| Deploy | Coordinate the chosen release and verification | Check integrated behavior/contracts | After Actions succeeds, an operator backs up and pulls/updates the chosen image |

Approve and Merge are separate actions: one records review acceptance; the other updates main. Publication is triggered by a relevant main push, normally produced by merging a PR. Closing an unmerged PR does not publish production. PR checks build a temporary image; only main publication uploads to GHCR. Neither stage automatically deploys the website.

Use Files changed to inspect diffs, Checks for automation and Review changes to approve or request changes. For local integration checks, fetch the PR branch into a clean worktree and verify with separate local data. After another PR merges, synchronize the current work branch using the fetch/merge commands below rather than overwriting remote history.

Review contracts, permissions/failures, dependencies, UI behavior, schema changes and docs. See [contributing](../../CONTRIBUTING.en.md), [GitHub review semantics](https://docs.github.com/en/pull-requests/reference/pull-request-reviews), [workflow triggers](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow) and the actual [ci.yml](../../.github/workflows/ci.yml) path/event rules.

### Start a feature

Check the worktree, update main and create a feature branch. Paper search is an example; name branches for the actual change:

```sh
git status
git switch main
git pull --ff-only
git switch -c feat/paper-search
docker compose -f compose.dev.yaml up --build -d --wait
```

Edit host source and verify the local page. Agree on API fields, types and database compatibility before changing shared contracts. Keep state in `docs/progress.json`, without separate allocation tables or status copies.

### Commit and merge

Run this guide's tests/build checks. Stage the files actually changed; a typical feature example is:

```sh
git diff
git add frontend backend docs
git diff --cached
git commit -m "Improve paper search"
git push -u origin feat/paper-search
```

Stage Dockerfile, Compose, README, `.env.example` or tool changes when relevant. Ignored dependencies, private configuration, databases and logs stay local. Open a PR, review contracts/checks/data changes, then merge main.

To incorporate changes already merged into main:

```sh
git fetch origin
git merge origin/main
```

Resolve conflicts in the editor, retain required behavior and rerun affected checks. After merge, other workspaces pull main and run the complete startup command to apply changed dependencies/configuration. Git updates source and `up --build` applies runtime recipes; neither automatically deploys production.

### Progress records

Update actual status, outcomes and checks in `docs/progress.json`, then render both views:

```sh
python tools/render_progress.py
python tools/render_progress.py --check
```

A PowerShell tool container can replace host Python:

```powershell
docker run --rm --mount "type=bind,source=$PWD,target=/workspace" -w /workspace python:3.12-slim python tools/render_progress.py
```

On Linux/macOS, preserve the host UID/GID:

```sh
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/workspace" -w /workspace python:3.12-slim python tools/render_progress.py
```

Commit code, dependencies, paired docs and generated progress together. Pin the previous milestone's mutable branch reference to its published commit before adding another milestone. Check only implemented and verified scope.

## From development to a production release

After relevant source merges to main, GitHub Actions builds/tests the `app` image and uploads it to public GHCR using the full commit tag. Wait for publish to succeed, then select that server version and pull/up as described in deployment. Development selects `web-dev`/`api-dev`; production selects `app`. Both use the same Dockerfile and dependency files, with mounts and startup behavior selected for the runtime context.

Routine server releases replace the application image, rather than reinstalling Docker Engine or editing files inside running containers. See [deployment and releases](deployment.md) for first setup, GHCR publication, versions, pull/up and rollback.

## Multiple environments and Git

Separate computers naturally have separate volumes. For multiple worktrees on one machine, use distinct Compose project names, for example `docker compose -p paperloom-alice -f compose.dev.yaml up --build`, and set distinct `DEV_WEB_PORT`/`DEV_API_PORT` values in that shell. Two applications must not write the same SQLite database.

This repository uses SHA-256. Use compatible Git and VS Code; some Explorer overlays cannot read this format. Check with:

```sh
git rev-parse --show-object-format
git status --short --branch
git log --oneline --decorate -5
```

## Optional native debugging

Requires host Node 22+ and Python 3.12+. From `backend/`, create a virtual environment, install `requirements-dev.txt`, and run `uvicorn app.main:app --host 127.0.0.1 --port 8091 --reload`. From `frontend/`, run `npm ci` and `npm run dev`. Windows uses `.venv\Scripts\python.exe`; POSIX uses `.venv/bin/python`. Native Vite proxies to `127.0.0.1:8091`, sharing the default port with container development; choose one environment or change the port.

## Skills and work cycle

Resolve skills by name from the installed catalog and read `SKILL.md` plus required resources. If unavailable, state the workflow/checks actually used. Skills support developer/research work; runtime website features need their own implementation.

| Task | Useful skills | Deliverable/check |
| --- | --- | --- |
| Requirements and project docs | `codegen-doc` | Grounded code overview, paired languages and separate targets/status |
| UI and interaction | `frontend-design`, `ui-ux-pro-max` | Design baseline, actual screenshots and viewport/theme checks |
| Source acquisition | `nature-literature-pipeline`, `nature-academic-search` | Official channels, ID/date semantics and limit/failure/version fixtures |
| Metadata and citations | `nature-ref-verifier` | Field verification, incomplete authors and unknown values |
| Paper analysis | `paperloom-fulltext-analysis`, `nature-paper-card`, `nature-paper-xray` | Material inventory, method/evaluation and evidence locators; required preparation/audit |
| Bilingual/PDF/figures | `nature-reader`, `pdf:pdf` | Source mappings and page/section/figure/layout checks |
| Browser verification | `playwright`, optional `web-design-guidelines` | Real flows, focus, empty states, responsiveness and recovery |
| Diagrams and future Zotero | `codegen-diagram`/`drawio-skill`, `zotero:Zotero` | Diagrams match code; connections/sync require real checks |

Define the FR/task, I/O, file owner and acceptance first. Implement, run focused checks, inspect actual data/UI, fix observed failures and recheck. Independent tasks can run in parallel; one person owns an edited file at a time.

## Before committing

Check the affected flow, build/tests, progress and both language documents. Shared code, `AGENTS.md` and public design enter Git. Keep `.env.local`, keys, databases, logs, personal records and `.local/` ignored. Actual server operations are handed over in a separate private local guide.

## Bounded catalog acceptance

For a development reduction, disable both collection and automatic publication verification, finish active work and create a consistent SQLite recovery backup first. Preview `python tools/catalog_sample.py --database data/dev.sqlite3 --target 300`; applying additionally requires `--apply --backup .local/catalog-before.sqlite3`. Under a write lock, records and dependent source rows selected for deletion must match the backup; stale snapshots with unchanged IDs but changed content are rejected. Backup paths support URI-reserved characters. All private library references are protected, source dependencies remain consistent, and old resumable scopes are archived. Re-enabling collection can grow the catalog again.

Run `python tools/catalog_quality.py --database data/dev.sqlite3 --target 300` for integrity, aliases, idempotent deduplication, direction/source coverage and the frozen public bibliographic case set. This is acceptance of the named sample, not a global retrieval/association recall estimate. Long CLI containers must disable the image web health check so an autoheal service does not restart them.

## ANA-01 model configuration

Append to the existing private `.env.local`; preserve administrator/database settings and never commit or print the key. `ANALYSIS_API_BASE_URL` is a Chat Completions base URL; the adapter appends `/chat/completions`. Non-loopback endpoints require HTTPS.

```dotenv
ANALYSIS_ENABLED=false
ANALYSIS_WORKFLOW=narrative
ANALYSIS_BILINGUAL=true
ANALYSIS_API_BASE_URL=https://your-provider.example/v1
ANALYSIS_MODEL=your-model-name
ANALYSIS_API_KEY=your-private-key
ANALYSIS_JSON_MODE=prompt
ANALYSIS_THINKING=true
ANALYSIS_STREAM=true
ANALYSIS_TIMEOUT_SECONDS=900
ANALYSIS_MAX_CHARS=
ANALYSIS_MAX_OUTPUT_TOKENS=
ANALYSIS_DAILY_REQUESTS=30
```

`narrative` is the default even if an old environment still contains `ANALYSIS_AUTO_REVIEW=true`. The new public workflow produces both languages in one whole-material request, with prompt constraints and basic JSON/nonempty-field checks. The old auto-review flag applies only after explicit selection of `ANALYSIS_WORKFLOW=legacy_review`. Do not switch to legacy mode just to continue old strict failures without considering their preserved attempts and allowance.

```sh
docker compose -f compose.dev.yaml config --quiet
docker compose -f compose.dev.yaml up -d --no-deps --force-recreate backend
```

Use `docker-compose` instead where standalone Compose is installed. Environment changes require backend recreation; source reload alone does not refresh environment variables. Preserve data volumes; no dependency/image rebuild is required for a prompt or application-source-only change. `ANALYSIS_ENABLED=false` keeps catalog generation off. Enable it only when automatic new-paper analysis and bounded backfill are desired; collection and publication-verification switches remain independent.

Blank/zero input settings send all acquired text; blank/zero output limits omit `max_tokens` and `max_completion_tokens`. The narrative workflow requires a single whole-material input; an explicit finite input cap that would split it fails before charging instead of silently truncating or adding calls. Provider context/output limits and extraction bounds still apply. Positive output caps remain an explicit provider setting. Timeout accepts 5..3600 seconds; 900 seconds is the selected long-request example. SSE waits for complete `stop` and `[DONE]` before saving/publication. Partial visible responses remain private, thinking fields are discarded, and timeout/incomplete output does not auto-repeat the request. `ANALYSIS_JSON_MODE=prompt` omits the endpoint response-format parameter while retaining JSON instructions; use `json_object` where supported. Optional `ANALYSIS_PROXY_URL` applies only to model calls; global proxies and redirects are not inherited.

`ANALYSIS_DAILY_REQUESTS` is a UTC-day allowance shared by actual public/private model requests, not a per-paper or money limit. One normal narrative job uses one request for both language versions. Started/failed/uncertain attempts remain counted. More allowance does not automatically retry a failure, and changing dates, prompt settings or reopening pages must not erase prior ledgers.

## One-paper API run and cost control

Keep catalog analysis off for a controlled test. Substitute actual paper ID and the already authorized shared daily cap:

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP --single-part --allow-abstract --run
```

The first command is read-only and never downloads, queues or calls the model. Execute the second only within the current authorized test scope; it prepares the one selected public paper and runs its applicable workflow. Omit `--allow-abstract` for body-only acceptance; the option permits only a complete-abstract fallback after body retrieval/parsing failure. Existing same-material successes are reused, and historical failed attempts are not silently reissued. Normal narrative generation has no second review request or automatic repair request. This implementation round makes no live API call; offline fixtures are not real model acceptance.

The runtime policy is `backend/app/analysis/policies/narrative.md`, loaded by `narrative.py` into the actual system message. Change these files for generation behavior; models do not independently read repository skills. Paper text remains untrusted user data. Verify the outgoing prompt/complete material, single-call budget, basic failure handling, unknown-reference tolerance, bilingual cache projection and legacy-result compatibility with offline providers before a charged trial.

Reading GET, refresh, language changes and reopening remain read-only and call-free. The page shows connected four-section prose and one collapsed related-source area per section, preserving old paragraph-to-source associations. It labels new output AI-generated, not verified. Raw responses/usage stay private; public failures use fixed safe codes, not provider response bodies or credentials.

## Legacy strict-review maintenance

The former per-claim facts/checks/issues contract, mandatory generation-plus-review pipeline and explicit digest-bound recovery tools are retained for historical jobs and `legacy_review` mode. They are not the default narrative workflow and must not be used to reclassify an old failed response as a newly successful one. Original attempts, source corrections, failed unattended trials and charges stay immutable. Existing qualified legacy caches may be read without another call. Maintenance details are isolated in the repository [analysis runbook](../../.agents/skills/paperloom-fulltext-analysis/references/runbook.md#legacy-two-phase-maintenance); do not send its maintenance notes as model instructions.
