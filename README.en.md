<p align="center"><img src="frontend/public/logo.svg" width="84" height="84" alt="PaperLoom logo" /></p>
<h1 align="center">PaperLoom</h1>
<p align="center">Paper discovery · Source checking · Research notes</p>
<p align="center"><a href="README.md">简体中文</a> · <strong>English</strong></p>
<p align="center"><a href="#run-locally">Run locally</a> · <a href="#usage">Usage</a> · <a href="#documentation">Documentation</a></p>
<p align="center">
  <img alt="React 19" src="https://img.shields.io/badge/React-19-5364ce?style=flat-square" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-strict-5364ce?style=flat-square" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Python-6d5dc5?style=flat-square" />
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-6d5dc5?style=flat-square" /></a>
</p>

PaperLoom is a web application for discovering and reading computer-science papers, with desktop/mobile layouts, Chinese/English interfaces and light/dark themes.

<p align="center"><img src="docs/assets/preview-desktop.png" width="100%" alt="PaperLoom desktop" /></p>
<details>
<summary>Mobile preview</summary>
<p align="center"><img src="docs/assets/preview-mobile.png" width="320" alt="PaperLoom mobile" /></p>
</details>

## Run locally

### 1. Prepare the environment

Install Git compatible with this repository's SHA-256 format, Docker and Docker Compose. On Windows, start Docker Desktop in Linux-container mode, then check:

```sh
docker version
docker compose version
```

`docker version` must show both Client and Server. Run the following commands in a host terminal.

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

## Usage

| Page | Operation |
| --- | --- |
| Discover | Browse cards, filter research topics and select curated/time order |
| Search | Find ingested papers by title, author, ID or keyword |
| Paper detail | Read abstracts, sources and available analysis; open originals/evidence locators |
| Saved papers/notes | Sign in to save papers, write notes and export BibTeX |
| Conferences | Inspect selected verified dates, tracks, time zones and official sources |
| My | Sign in/out and configure language, theme and interests |

The current version contains bounded source imports and curated reading examples; covers are application illustrations. See the [user guide](docs/en/usage.md) for operations and content scope.

## Documentation

| Document | Content |
| --- | --- |
| [User guide](docs/en/usage.md) | Reading, login, saved papers, notes and export |
| [Development](docs/en/development.md) | Docker development, reload, shared Git workflow, tests and commits |
| [Deployment and releases](docs/en/deployment.md) | First server setup, image transfer, updates, backups and rollback |
| [Progress](docs/en/progress.md) | Implemented scope, pending work and milestone history |
| [Architecture](docs/en/architecture.md) | Services, modules, data and contracts |
| [Design](docs/en/design.md) | Visual rules, layout, themes and interaction |
| [Requirements](docs/en/requirements.md) | Features and acceptance scope |
| [Technical plan](docs/en/technical-plan.md) | Acquisition, recommendation and paper analysis |
| [Roadmap](docs/en/roadmap.md) | Iteration order and acceptance |
| [Handoff](docs/en/handoff.md) | Current baseline and code reading order |

[Documentation and maintenance index](docs/README.md) · [中文文档](docs/zh-CN/README.md)

## License

Application code and original interface assets use the [MIT License](LICENSE). Paper metadata, PDFs and figures retain their source terms.
