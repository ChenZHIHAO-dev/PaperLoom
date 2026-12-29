<p align="center"><img src="frontend/public/logo.svg" width="84" height="84" alt="PaperLoom logo" /></p>
<h1 align="center">PaperLoom</h1>
<p align="center">Paper discovery · Source checking · Research notes</p>
<p align="center"><a href="README.md">简体中文</a> · <strong>English</strong></p>
<p align="center"><a href="#interface-preview">Preview</a> · <a href="#run-locally">Run locally</a> · <a href="#collaboration">Collaboration</a> · <a href="#project-structure">Structure</a> · <a href="#documentation">Documentation</a></p>
<p align="center">
  <a href="https://github.com/ChenZHIHAO-dev/PaperLoom/actions/workflows/ci.yml"><img alt="main build and publication status" src="https://github.com/ChenZHIHAO-dev/PaperLoom/actions/workflows/ci.yml/badge.svg?branch=main&amp;event=push" /></a>
  <a href="https://github.com/ChenZHIHAO-dev/PaperLoom/pkgs/container/paperloom"><img alt="Public GHCR image" src="https://img.shields.io/badge/GHCR-public-5364ce?style=flat-square&amp;logo=github" /></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-6d5dc5?style=flat-square" /></a>
</p>
<p align="center">
  <a href="Dockerfile"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-5364ce?style=flat-square&amp;logo=python&amp;logoColor=white" /></a>
  <a href="Dockerfile"><img alt="Node.js 22" src="https://img.shields.io/badge/Node.js-22-5364ce?style=flat-square&amp;logo=nodedotjs&amp;logoColor=white" /></a>
  <a href="frontend/package.json"><img alt="React 19" src="https://img.shields.io/badge/React-19-5364ce?style=flat-square&amp;logo=react&amp;logoColor=white" /></a>
  <a href="frontend/package.json"><img alt="TypeScript 5.8" src="https://img.shields.io/badge/TypeScript-5.8-5364ce?style=flat-square&amp;logo=typescript&amp;logoColor=white" /></a>
  <a href="backend/requirements.txt"><img alt="FastAPI 0.165" src="https://img.shields.io/badge/FastAPI-0.165-6d5dc5?style=flat-square&amp;logo=fastapi&amp;logoColor=white" /></a>
  <a href="compose.dev.yaml"><img alt="Docker Compose v2" src="https://img.shields.io/badge/Docker-Compose_v2-6d5dc5?style=flat-square&amp;logo=docker&amp;logoColor=white" /></a>
</p>

PaperLoom is a web application for discovering and reading computer-science papers, with desktop/mobile layouts, Chinese/English interfaces and light/dark themes.

## Interface preview

Desktop Discover page:

<p align="center"><img src="docs/assets/preview-desktop.png" width="100%" alt="PaperLoom desktop" /></p>
<details>
<summary>Mobile preview</summary>
<p align="center"><img src="docs/assets/preview-mobile.png" width="320" alt="PaperLoom mobile" /></p>
</details>

## Run locally

### 1. Prepare the environment

Install Git compatible with this repository's SHA-256 format, Docker and Docker Compose v2. On Windows, start Docker Desktop in Linux-container mode, then check:

```sh
docker version
docker compose version
```

`docker version` must show both Client and Server. Run the following commands in a host terminal. Images provide Python 3.12 and Node.js 22 for the default Docker development workflow; separate project Python/Node installations on the host are unnecessary.

### 2. Get the project and configure an account

```sh
git clone https://github.com/ChenZHIHAO-dev/PaperLoom.git
cd PaperLoom
```

PowerShell:

```powershell
if (-not (Test-Path -LiteralPath .env.local)) {
    Copy-Item .env.example .env.local
}
```

Linux/macOS:

```sh
if [ ! -f .env.local ]; then cp .env.example .env.local; fi
```

Set `ADMIN_USERNAME` and `ADMIN_PASSWORD` in `.env.local`. Retain existing configuration. These values initialize the administrator on first use; registration is closed.

### 3. Build and start

Run from the repository root containing `compose.dev.yaml`:

```sh
docker compose -f compose.dev.yaml config --quiet
docker compose -f compose.dev.yaml up --build -d --wait
docker compose -f compose.dev.yaml ps
```

The first start downloads base images and dependencies. `--build` prepares images using build cache, `-d` runs in the background, and `--wait` waits for backend health and frontend running state. `config --quiet` is silent on success.

| Entry | Address |
| --- | --- |
| Web | [http://127.0.0.1:5173](http://127.0.0.1:5173) |
| API documentation | [http://127.0.0.1:8091/docs](http://127.0.0.1:8091/docs) |

### 4. Inspect and stop

Read recent logs:

```sh
docker compose -f compose.dev.yaml logs --tail=80 backend frontend
```

Stop the local instance:

```sh
docker compose -f compose.dev.yaml down
```

The local data volume remains. Use the step-3 startup command for subsequent runs.

### 5. Edit and verify

Keep containers running and edit host `frontend/src/` or `backend/app/`; Vite/Uvicorn reload mounted changes. Repeat step 3 after dependency, Dockerfile or unmounted image-file changes. Before committing, run:

```sh
docker compose -f compose.dev.yaml exec backend python -m pytest -q -p no:cacheprovider
docker compose -f compose.dev.yaml exec frontend npm run build
```

## Collaboration

The project uses **feature branch → PR → peer review → merge to main**. Each concurrent task has one branch; updates to the same task continue on that branch. Check automated results, contract changes and actual behavior before merging. `Approve` records review acceptance; `Merge` integrates the change into main.

```text
Feature branch → local verification → PR checks and review → merge to main
  → Actions builds/verifies/uploads to GHCR → operator deploys a chosen version
```

Relevant frontend/backend, dependency and build changes on main publish an image; documentation-only changes normally skip builds. GHCR stores images; containers run locally or on servers. Website deployment is a separate step after publication.

[Contributing](CONTRIBUTING.en.md) covers development constraints and review requirements. [Development](docs/en/development.md#two-developer-example) provides a two-developer example, Git commands and checks; [deployment](docs/en/deployment.md) covers image and website updates.

## Usage

| Page | Operation |
| --- | --- |
| Discover | Browse published posts by topic, search their content and sort by publication time |
| Papers | Search and filter the public catalog, skim abstracts and sign in to save papers or start a linked post with Write |
| [Publish](docs/en/usage.md#publish-and-read-paper-cards) | Sign in and select ＋ Publish. Import notes, use split preview, attach figures or request AI assistance. Only the title and body are required |
| Paper detail | Read abstracts, sources and available analysis; open originals/evidence locators |
| My space | Manage saved papers, private PDFs, notes, published posts, drafts and archived posts |
| Conferences | Inspect selected verified dates, tracks, time zones and official sources |
| Settings and AI chat | Open Settings in My space for theme, language, topics and model configuration. AI conversations are private |

The current version contains bounded source imports and curated reading examples; covers are application illustrations. See the [user guide](docs/en/usage.md) for operations and content scope.

## Project structure

```text
PaperLoom/
  frontend/
    src/features/       Feature-owned pages, requests and state
    src/shared/         Stable controls, transport and public types
    public/             Logo and static assets
  backend/
    app/                Feature APIs and business logic
    tests/              Backend tests
    requirements*.txt   Runtime and development dependencies
  .github/workflows/    PR checks and GHCR publication
  deploy/              Image verification/retention and deployment examples
  docs/
    zh-CN/              Chinese usage, design, development and releases
    en/                 Matching English guides
    assets/             Interface screenshots
    progress.json       Single maintained capability/progress source
  tools/                Documentation tools
  Dockerfile            Development and production build stages
  compose.dev.yaml      Local Vite + API with mounted source
  compose.yaml          Production app and separate data volume
  .env.example          Local configuration example
  CONTRIBUTING.md       Contribution/review entry point
  DESIGN.md             Frontend design-rule entry point
  AGENTS.md             Shared development rules; modules have their own
```

Frontend/backend features own their workflows; shared layers hold stable foundations. `.env.local`, databases, logs and `.local/` working material remain environment-local and are excluded from Git and production images.

## Documentation

| Document | Content |
| --- | --- |
| [User guide](docs/en/usage.md) | Reading, login, saved papers, notes and export |
| [Contributing](CONTRIBUTING.en.md) | Contribution workflow, development constraints and PR review |
| [Development](docs/en/development.md) | Docker development, reload, shared Git workflow, tests and commits |
| [Deployment and releases](docs/en/deployment.md) | GHCR releases, server layout, updates, backups and rollback |
| [Progress](docs/en/progress.md) | Implemented scope, pending work and milestone history |
| [Architecture](docs/en/architecture.md) | Services, modules, data and contracts |
| [Frontend design](docs/en/design.md) | Color, bilingual type, responsive layouts and dialogs; agent entry: [DESIGN.md](DESIGN.md) |
| [Requirements](docs/en/requirements.md) | Features and acceptance scope |
| [Technical plan](docs/en/technical-plan.md) | Acquisition, recommendation and paper analysis |
| [Roadmap](docs/en/roadmap.md) | Iteration order and acceptance |
| [Handoff](docs/en/handoff.md) | Current baseline and code reading order |

[Documentation and maintenance index](docs/README.md) · [中文文档](docs/zh-CN/README.md)

## License

Application code and original interface assets use the [MIT License](LICENSE). Paper metadata, PDFs and figures retain their source terms.
