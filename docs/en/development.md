# Development and collaboration

[中文](../zh-CN/development.md) | [English](../en/development.md)

The team default is **edit the Git worktree on the host with VS Code/Codex, run frontend/backend dependencies in Docker Compose, and use mounted source for reload**. Do not hand-edit files inside a container. Native Node/Python remains an optional debugging path; validate changes in containers and a production build before merging.

Start with [handoff](handoff.md), [progress](progress.md) and the nearest `AGENTS.md`. See [architecture](architecture.md) for boundaries and the [technical plan](technical-plan.md) for core work.

## First start

Install Git, a running Linux-container Docker engine and Docker Compose. From the repository root:

```sh
git clone https://github.com/ChenZHIHAO-dev/PaperLoom.git
cd PaperLoom
```

Copy configuration in PowerShell:

```powershell
Copy-Item .env.example .env.local
```

Use `cp .env.example .env.local` in a POSIX shell. Set your own administrator username/password in `.env.local`, then start:

```sh
docker compose -f compose.dev.yaml config --quiet
docker compose -f compose.dev.yaml up --build
```

Open **http://127.0.0.1:5173**. The backend/OpenAPI is **http://127.0.0.1:8091/docs**. Registration is closed; sign in with your configured administrator. Each developer keeps a private environment file and local data volume. Real configuration stays out of Git.

## Editing, reload and dependencies

| Action | Procedure |
| --- | --- |
| Change UI, styles or backend behavior | Edit the host Git worktree; Vite/Uvicorn reload mounted source |
| Change Python/npm dependencies, lockfiles or Dockerfile | Update the dependency files and run `up --build` again |
| Inspect services | `docker compose -f compose.dev.yaml ps` |
| Read logs | `docker compose -f compose.dev.yaml logs --tail=60 backend frontend` |
| Stop development | `docker compose -f compose.dev.yaml down`; the data volume remains |

Development has two services: Node 22 Vite and Python 3.12 API. Vite reaches `http://backend:8091`. Source is mounted read-only inside containers while remaining editable on the host; host `node_modules`/`.venv` cannot replace container dependencies. `API_PROXY_TARGET` configures only the Vite server.

Frontend requests live in `frontend/src/features/*/api.ts`. Keep route/Pydantic contracts aligned with `frontend/src/shared/types.ts`. Agree on fields, nulls, access and failure behavior before separate implementations.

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

Exercise the changed real flow: login/logout, search, detail, saved papers, note refresh, export and source success/failure/duplicates/version protection. UI changes cover desktop/mobile, language/theme, long titles, empty results, keyboard and the scroll dock. The current baseline contains 21 backend tests; add tests that distinguish wrong behavior for new features.

Production validation uses one image, rather than the Vite development server. Development binds API port 8091 by default; choose another `APP_PORT` for side-by-side production checks, using the production configuration's separate data volume:

```powershell
$env:APP_PORT='18091'
$env:APP_VERSION='local'
docker compose build app
docker compose up -d --no-build --wait
```

In POSIX shells use `export APP_PORT=18091` and `export APP_VERSION=local`. Check health and the main flow, then run `docker compose down`. Start `compose.dev.yaml` for development and `compose.yaml` for production separately.

## Branches and progress

This handoff may be completed directly on `main`. Subsequent features use independent branches. Coordinate file ownership before work:

```sh
git switch main
git pull --ff-only
git switch -c feat/data-01-incremental-ingestion
```

Keep one task/file scope per branch. Before committing, inspect the diff, tests, both language documents and progress. Push the branch and open a PR. The integration owner checks contracts, data migration and the actual flow before merging. Resolve conflicts with the file owner, preserve required behavior from both sides, and rerun affected checks.

Update status, task ownership and milestones only in `docs/progress.json`, then run:

```sh
python tools/render_progress.py
python tools/render_progress.py --check
```

If host Python is unavailable, use a one-shot tool container. PowerShell:

```powershell
docker run --rm --mount "type=bind,source=$PWD,target=/workspace" -w /workspace python:3.12-slim python tools/render_progress.py
```

On Linux/macOS, pass the host UID to avoid root-owned generated files:

```sh
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/workspace" -w /workspace python:3.12-slim python tools/render_progress.py
```

Record actual scope, checks and contributors. Leave unfinished items unchecked. Add a milestone for each handoff instead of timestamped document copies. Commit both generated `progress.md` views with the source data.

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
| Paper analysis | `nature-paper-card`, `nature-paper-xray` | Material inventory, method/evaluation and evidence locators; required preparation/audit |
| Bilingual/PDF/figures | `nature-reader`, `pdf:pdf` | Source mappings and page/section/figure/layout checks |
| Browser verification | `playwright`, optional `web-design-guidelines` | Real flows, focus, empty states, responsiveness and recovery |
| Diagrams and future Zotero | `codegen-diagram`/`drawio-skill`, `zotero:Zotero` | Diagrams match code; connections/sync require real checks |

Define the FR/task, I/O, file owner and acceptance first. Implement, run focused checks, inspect actual data/UI, fix observed failures and recheck. Independent tasks can run in parallel; one person owns an edited file at a time.

## Before committing

Check the affected flow, build/tests, progress and both language documents. Shared code, `AGENTS.md` and public design enter Git. Keep `.env.local`, keys, databases, logs, personal records and `.local/` ignored. Actual server operations are handed over in a separate private local guide.
