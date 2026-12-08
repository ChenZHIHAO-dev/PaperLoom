# System architecture

[中文](../zh-CN/architecture.md) | [English](../en/architecture.md)

This page describes the current demo. Use [requirements](requirements.md) for targets, [progress](progress.md) for implementation status, [technical plan](technical-plan.md) for the next data/recommendation/analysis design, and [deployment](deployment.md) for runtime configurations.

## Runtime structure

The frontend uses React, TypeScript and Vite; the backend uses FastAPI and SQLite. A production application serves the compiled pages, static assets and `/api/v1` behind an HTTPS reverse proxy. In development, Vite proxies API requests to the backend.

```mermaid
flowchart LR
    B[Desktop / mobile browser] --> P[HTTPS reverse proxy]
    P --> A[FastAPI: pages and API]
    A --> D[(SQLite: papers and user data)]
    A --> J[Source executor: one worker thread]
    J --> S[arXiv / USENIX / PMLR / Crossref / IEEE]
    S --> J
    J --> D
    C[Bundled papers and curated reading examples] --> A
```

Ordinary browsing reads the local database. Feed/search filter the full local collection before bounded offset/limit pages and return filtered totals. Search preserves literal keyword behavior and exposes matched metadata fields/snippets; it does not infer method adoption. Pure topic classification uses a bounded public-material cache, excluding user state. Administrators trigger requests or enable persisted rolling schedules against registered sources. The application does not currently load models on the web server; generation, embeddings and reranking are future integrations.

## Feature boundaries

| Feature | Frontend directory | Backend directory / responsibility |
| --- | --- | --- |
| Login and sessions | `features/auth` | `auth`: login, logout, sessions and closed registration |
| Discovery and source status | `features/discover` | `feed`: list filters/order; `sources`: adapters, jobs and cache |
| Search | `features/search` | `search`: queries and filters |
| Paper detail | `features/paper` | `papers`: metadata, material scope, curated cards and locators |
| Saved papers and notes | `features/library`, notes in detail | `library`: owner-scoped records |
| My and preferences | `features/settings` | The UI stores language/theme/interests locally; `topics` also exposes a preference API |
| Conferences | `features/deadlines` | `deadlines`: CCF directory, daily date cache, official adapters, state and pagination |
| Citation export | Saved/detail entry points | `export`: BibTeX and RIS |

Frontend paths are relative to `frontend/src/`; backend paths are relative to `backend/app/`. The entry composes routes and layout. Feature forms, validation, request state and styling stay within their feature. Shared infrastructure provides transport, types, security primitives, database connections and stable visual controls.

## Acquisition and reading records

DATA-01 round one adds frozen scopes and atomic page checkpoints; see [usage](usage.md) for registered sources and limits. Replaced material is stored in `source_versions`; only completed source scopes advance their own `source_watermarks`. A lifecycle poller dispatches persisted due schedules through short leases and resumes budget-paused scopes.

```mermaid
flowchart TD
    U[Administrator refresh] --> Q[Create or reuse job]
    Q --> F[Fixed sources: throttle / timeout / cache]
    F --> V[Parse and validate IDs, URLs, dates and fields]
    V --> I[Upsert by stable paper ID]
    I --> M[Record actual channel and material scope]
    M --> R[Discovery / search / detail]
    F -->|Source unavailable| E[Record failure and retain existing papers]
    E --> R
```

- arXiv first uses the official Atom query API. If unavailable, it uses the registered official `cs.DC` Atom feed. Manual jobs use configurable page size/budgets and resumable checkpoints. Feed dates are announcement dates; the paper ID provides its first-submission year.
- USENIX and PMLR page through a frozen official OSDI/ICML 2025 catalog snapshot; Crossref/AAAI and credentialed IEEE use native query paging and source-specific date windows. This adapter currently supplies bibliographic data and does not infer abstracts or experiments from titles.
- Requests share a minimum 3.2-second interval and limits on wait time, response size and redirect hosts. Cache validators are bound to the actual request URL.
- Stable IDs preserve user bookmarks and notes during upsert; older arXiv versions cannot replace newer records.
- A single-thread executor runs source jobs. SQLite stores their state. After restart, unfinished jobs are marked interrupted; enabled schedules recover and resume saved checkpoints after lease expiry, while administrators can also retry manually.

This bounded import path is the current ingestion foundation. Registered topic rules map the six computing directions and eight concrete embodied directions across sources. Bibliographic publication linkage runs as a separate cached stage against Crossref/DBLP and overlays public records without rewriting acquisition metadata or private notes. Cross-source canonical identities retain native bibliographies and old-ID aliases; provider failures have persisted cooldowns and successful no-match differs from incomplete lookup. Broader edition coverage and fuzzy identity decisions remain extensions.

Reading states include `metadata_only`, `editorial_demo` and `source_grounded_excerpt`. Imports initially expose the material actually obtained. Editorial examples declare their scope. Reviewed cards can include field-level page links and experiment conditions and bind them to a source version. A mismatched version does not receive that curated card.

Registered CVPR/CoRL catalogs join the finite-snapshot path. OpenReview uses public accepted-paper topic searches, validates exact public venue IDs and keeps true modification dates separate from acceptance dates. Native ordering is not trusted for early stopping; every frozen topic query must exhaust or remain incomplete. Its raw note payload is not persistently cached. The administrator schedule PATCH changes only the enabled flag, preserving scope, interval and active leases.

## Data and state

| Data | Storage | Use |
| --- | --- | --- |
| Papers | SQLite `papers` | Stable ID and JSON record with source/version fields |
| Users and sessions | SQLite `users`, `sessions` | Password hashes, hashed session tokens and expiry |
| Saved papers and notes | SQLite `library` | User–paper association, filtered by owner |
| Schedule | SQLite `source_schedule` | Enabled state, rolling scope, next/last runs and short dispatch leases |
| Publication links | SQLite `publication_*` tables | Bibliographic identity evidence, publication year, retry cache and batch state |
| Source state, cache and jobs | SQLite `source_*` tables | Outcomes, cache validators, job state and failures |
| Preference API | SQLite `preferences` | Backend API exists; the current UI still stores interests on the device |
| Language, theme and UI interests | Browser localStorage | Device-level interface preferences |
| Conference dates | `deadlines/directory.json`, `catalog.json` and a persistent date cache | Classifications separate from annual events; track, zone, precision and provenance retained |
| Curated reading cards | `papers/reading_cards.json` | Reviewed fields and locators applied to matching reading records |

Conference events separate abstracts, full papers, notifications, supplementary material and camera-ready dates, including distinct regular/industry tracks. Date-only events keep that precision; unchecked dates remain unknown. Classifications remain versioned; annual dates are refreshed daily with official and community check times kept separate.

## Access and deployment

Guests can browse papers, search and conference dates. Saving, notes and exports require login; source refresh requires an administrator. Registration is closed. Sessions use HttpOnly and SameSite cookies with Secure enabled for HTTPS. Write requests check origins, and private notes are scoped to their owner.

Production now runs an app container through Docker Compose, with Caddy forwarding to host loopback 8091. The image contains backend runtime/source and frontend dist; SQLite uses a separate production volume. The retired native deployment and unit are consolidated in a root-only archive; original paths have been removed. Development uses separate Vite/API services with mounted host source and an independent volume. See [development](development.md) and [deployment](deployment.md).

The server entry point is `/opt/paperloom/README.md`, with active configuration under `docker/` and the native archive under `legacy/`. Docker is system software; the engine and current containerd store manage image/container data under `/var/lib/docker/` and `/var/lib/containerd/`. The production volume mounts at `/data/`. Production runs one app container; local development uses Vite/API containers. See [deployment directories](deployment.md#architecture-and-directories) for paths and inspection commands.

A small CPU host can provide the web/API/database entry. Future model services can run elsewhere through explicit interfaces. Measure data size, concurrent writes, job waiting time and model cost before replacing the database or execution model.

Runtime credentials are injected by the operator. Databases, local logs, caches and personal configuration stay outside Git; shared `AGENTS.md`, code and public design documentation are version-controlled.

Publication verification has its own `publication_check_schedule` flag and retry-day policy, independent of `source_schedule`. Collection completion only releases its lease. The idle scheduler checks the independent flag before queueing and again before an automatic callback starts; manual checks bypass that flag but retain per-paper/provider deadlines. Pending record deadlines migrate to seven days from their last check; interval saves reschedule only pending results.

## Conference data and refresh

`deadlines/directory.json` stores classifications and `catalog.json` checked official snapshots. A background refresher reads registered public date data, with a dedicated ICML official adapter for complete milestones. The derived cache lives beside the database in the persistent production data directory, separate from bookmarks and notes. Failed refreshes retain previous good data; list requests do not fetch upstream pages. APIs filter/sort before pagination and link indexed papers through publication-venue evidence.
