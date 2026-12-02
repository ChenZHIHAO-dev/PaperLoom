# PaperLoom

A calm, bilingual workspace for discovering, reading, and collecting research papers.

PaperLoom is a responsive web application for research reading. Browse a visual paper feed, search the collection, open the original abstract alongside reading notes, and save papers to a personal library. The interface supports Chinese and English, plus light, dark and system appearance.

## Demo scope

- Curated research papers plus bounded imports from official arXiv and USENIX OSDI sources.
- Topic filters, search, paper details and a simple demonstration feed.
- Administrator sign-in, saved papers, personal notes and BibTeX/RIS export.
- Conference dates, submission tracks, original time zones and official source links; unknown dates stay unconfirmed.
- Responsive desktop and mobile layouts.

The feed uses topic filters and chronological ordering. New imports contain source metadata and available abstracts; technical reading notes are not generated automatically. Curated example notes are labeled, and the PagedAttention example links its reviewed sections and experimental conditions to PDF pages. Original diagram-like card covers are reading illustrations, not extracted paper figures. Public registration is closed.

## Paper sources

Open the source panel on Discover. An administrator can refresh the two registered adapters:

| Source | Acquisition | Current limit |
| --- | --- | --- |
| arXiv | Official Atom query API for `cs.DC`/`cs.LG`; official `cs.DC` Atom feed when the query service is unavailable | Up to 12 entries per refresh; feed dates are announcement dates |
| USENIX OSDI 2025 | Links on the official technical-sessions page | First 12 paper records; metadata only until further material is reviewed |

The backend stores imports locally and ordinary browsing does not contact upstream sites. Requests are spaced by at least 3.2 seconds, use response-size/time limits and conditional caching, and preserve existing records when a source fails. The source panel shows the channel actually used and the last outcome. A completed refresh is cached for 15 minutes; failed jobs have a one-minute retry cooldown. This demo does not ingest all conferences or all arXiv categories.

Conference dates are a checked snapshot with per-event sources, precision and verification time. They are not refreshed automatically. Separate regular and industry tracks are retained; an open full-paper deadline does not reopen a closed abstract deadline.

## Run locally

Requires Python 3.12+ and Node.js 22+.

1. Copy `.env.example` to `.env.local` and set your administrator credentials. Keep this file private.
2. Install the backend and start it:

```sh
cd backend
python -m venv .venv
# Activate .venv for your shell, then:
python -m pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8091
```

3. In another terminal, start the frontend:

```sh
cd frontend
npm ci
npm run dev
```

Open the address printed by Vite. Its development proxy forwards `/api` to the backend. Sign in using the credentials in your local environment file.

## Production

```sh
docker compose up -d --build
```

The container serves the production frontend and API together. The default host binding is `127.0.0.1:8091`; use an existing HTTPS reverse proxy for a dedicated subdomain. Application data persists in a named volume. Set the public origin and secure-cookie setting for HTTPS deployment.

See [deployment](docs/deployment.md) for configuration and [development](docs/development.md) for module boundaries and contribution guidance.

## Structure

```text
frontend/src/features/   Feature-owned screens, forms and data access
backend/app/            Feature APIs and services with shared infrastructure
deploy/                 Generic reverse-proxy examples
docs/                   Usage, development and deployment
```

Feature workflows remain independent. Shared code is reserved for stable transport, contracts, database/security utilities, visual tokens and small UI primitives.

## 中文说明

PaperLoom 提供论文发现、摘要对照阅读、收藏、笔记与引用导出，支持中英文界面和浅色／深色／跟随系统主题。管理员可刷新官方 arXiv 与 OSDI 来源；新获取条目显示真实材料范围，已有精读示例提供原文定位。会期显示已核验的日期、时区和分轨信息。Embedding、Reranker 和自动生成模型服务可在后续独立接入。

管理员凭据通过本地环境文件配置，注册暂未开放。开发规划、本地指令、真实配置与用户数据不属于公开仓库。

## License

Application code and original interface assets are MIT licensed. Paper metadata and linked publications retain their respective source terms; links do not grant redistribution rights to the original PDFs or figures.
