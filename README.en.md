<p align="center"><img src="frontend/public/logo.svg" width="84" height="84" alt="PaperLoom logo" /></p>
<h1 align="center">PaperLoom</h1>
<p align="center">Paper discovery · Source checking · Research notes</p>
<p align="center"><a href="README.md">简体中文</a> · <strong>English</strong></p>
<p align="center"><a href="#quick-start">Quick start</a> · <a href="docs/en/usage.md">User guide</a> · <a href="docs/en/development.md">Development</a> · <a href="docs/en/handoff.md">Handoff</a> · <a href="docs/en/progress.md">Progress</a> · <a href="docs/README.md">Documentation</a></p>
<p align="center">
  <img alt="React" src="https://img.shields.io/badge/React-19-5364ce?style=flat-square" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-strict-5364ce?style=flat-square" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Python-6d5dc5?style=flat-square" />
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-6d5dc5?style=flat-square" /></a>
</p>

---

PaperLoom supports computer-science paper discovery and reading across mobile and desktop. The implemented baseline is the application foundation, accounts/saved notes/citation export and bounded integration of two official sources. **Continuous acquisition/screening, personalized recommendation and automatic analysis are the principal next tasks.**

See [progress](docs/en/progress.md) for scope, claims and milestone changes. `docs/progress.json` is the single maintained source, rendered into both language views.

## Preview

<p align="center"><img src="docs/assets/preview-desktop.png" width="100%" alt="PaperLoom desktop" /></p>
<details>
<summary>Mobile preview</summary>
<p align="center"><img src="docs/assets/preview-mobile.png" width="320" alt="PaperLoom mobile" /></p>
</details>

## Quick start

**Team default: edit code on the host with VS Code/Codex; run dependencies and reload through Docker Compose.** Source stays in the Git worktree, not hand-edited inside containers. Every developer has private configuration and local data.

Requires Git, a running Linux-container Docker engine and Docker Compose. On Windows, open Docker Desktop and check that `docker version` shows both Client and Server before continuing:

```sh
git clone https://github.com/ChenZHIHAO-dev/PaperLoom.git
cd PaperLoom
```

In a POSIX shell:

```sh
cp .env.example .env.local
```

PowerShell uses `Copy-Item .env.example .env.local`. Copy only when configuration is missing; retain an existing `.env.local`. Set administrator credentials, then validate and start in the background:

```sh
docker compose -f compose.dev.yaml config --quiet
docker compose -f compose.dev.yaml up --build -d --wait
docker compose -f compose.dev.yaml ps
```

`config --quiet` only validates configuration and is silent on success. `--build` builds images from the Dockerfile using available cache; `-d` runs services in the background; `--wait` waits for running services or configured health checks. This project checks backend health and frontend running state. The first build downloads base images and dependencies.

- Web: **http://127.0.0.1:5173**
- Backend/OpenAPI: **http://127.0.0.1:8091/docs**
- Frontend/backend source updates reload; rebuild after dependency or Dockerfile changes.
- `docker compose -f compose.dev.yaml down` stops services while retaining the development volume.

Use the full command above as the everyday default. Saving mounted `frontend/src/` or `backend/app/` source triggers reload; after changing only these files, a later start may omit `--build`: `docker compose -f compose.dev.yaml up -d --wait`. Retain `--build` for dependency files, lockfiles, Dockerfile or unmounted image files. `down` does not build images, commit Git changes or deploy the server.

For the first start, check out the required branch/revision, including the Dockerfile, dependency files and Compose configuration, then run the full command to build the specified runtime. Runtime configuration and development data are stored separately on each host. See development guidance for mounts and version consistency; no directly pullable PaperLoom prebuilt image is published yet.

See [development](docs/en/development.md) for ports, checks and optional native debugging.

## Available foundation

| Area | Current scope |
| --- | --- |
| Discovery/search | Basic topic/time order and local title, author, ID and keyword search |
| Reading/sources | Original titles/abstracts, material scope, curated questions and selected v1 evidence locators |
| Personal records | Administrator login, saved papers, private notes, BibTeX/RIS; registration closed |
| Paper sources | Official arXiv query/Atom fallback and OSDI list, up to 12 entries each per refresh |
| Conferences | Selected date snapshot with source, track and original zone |
| Interface | Languages, themes, mobile/desktop and global scroll navigation |

Imports show the material actually obtained. Curated examples and model output are distinct; no automatic LLM analysis service is integrated yet. Covers are application illustrations.

## Shared next work

Near-term tasks are **DATA-01: continuous ingestion/verification**, **REC-01: recommendation baseline/evaluation**, and **ANA-01: evidence-grounded analysis**. They are unassigned. See the [technical plan](docs/en/technical-plan.md) for subproblems/upstream references and [handoff](docs/en/handoff.md) for suggested interfaces/file ownership.

This handoff may land on `main`; later features use `feat/...` branches and PRs. Read root/module `AGENTS.md`, agree on contracts, files and acceptance, then implement. Update the progress source and regenerate:

```sh
python tools/render_progress.py
python tools/render_progress.py --check
```

A tool-container command for hosts without Python is in the development guide. Before adding a new milestone, pin the previous `main` entry to its published commit.

## Docker images and production

Development has separate Vite/API services. Production puts compiled frontend assets and the API into one image; data and secrets remain outside it:

```sh
docker compose build app
docker compose up -d --no-build --wait
```

Production defaults to 8091, which conflicts with the development API; set another `APP_PORT` for side-by-side checks. Record source commit, image tag/ID and checks. Use `save/load` for the tested course-delivery image; see [deployment/delivery](docs/en/deployment.md).

**The agreed target is Docker development and Docker production releases; the live service still uses venv/systemd/Uvicorn/Caddy, and OPS-01 migration is unfinished.** The production image is locally verified; server installation and initial cutover await explicit authorization, retaining the original service for rollback. The maintainer shares actual server operations privately.

The current server application directory directly holds backend source, the Python virtual environment and frontend `dist/`. After a Docker cutover, a production image provides those application files, with runtime configuration and a production data volume supplied separately. Caddy forwards to the application in both cases. GitHub pushes and local `up/down` do not automatically deploy production.

## Structure and docs

```text
frontend/src/features/   frontend feature modules
backend/app/             backend APIs, sources and data services
docs/zh-CN/              Chinese documentation
docs/en/                 English documentation
docs/progress.json       single status, work-item and milestone source
tools/                   progress renderer
deploy/                  generic deployment examples
```

[Requirements](docs/en/requirements.md) · [Architecture](docs/en/architecture.md) · [Roadmap](docs/en/roadmap.md) · [Design](docs/en/design.md) · [Development](docs/en/development.md)

Version shared code, paired documentation and English `AGENTS.md`. Keep personal configuration, databases, logs and `.local/` outside Git. The repository retains SHA-256; use compatible Git or VS Code.

## License

Application code and original interface assets use the [MIT License](LICENSE). Paper metadata, PDFs and figures retain their original source terms.
