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

Ordinary browsing reads the local database. Feed/search filter the full local collection before bounded offset/limit pages and return filtered totals. Search preserves literal keyword behavior and exposes matched metadata fields/snippets; it does not infer method adoption. Pure topic classification uses a bounded public-material cache, excluding user state. Administrators trigger requests or enable persisted rolling schedules against registered sources. The application does not currently load models on the web server; automatic public-abstract analysis uses a configured external model API; embeddings and reranking remain future integrations.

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

Optional ingestion `max_new_papers` accepts integers from 1 to 10000. Null preserves unlimited behavior and legacy job hashes; the field is excluded from watermark scope keys. Atomic page commits count only new canonical papers across sources. A partially committed page retains its cursor. A `limited` job does not receive one-minute continuation, including after a provider error; it waits for the saved interval. The next job resets the allowance and carries `continuation_from_job_id`, frozen dates, checkpoints and finite catalog snapshots forward, preserving the unprocessed page tail.

Publication verification has its own `publication_check_schedule` flag and retry-day policy, independent of `source_schedule`. Collection completion only releases its lease. The idle scheduler checks the independent flag before queueing and again before an automatic callback starts; manual checks bypass that flag but retain per-paper/provider deadlines. Pending record deadlines migrate to seven days from their last check; interval saves reschedule only pending results.

## Conference data and refresh

`deadlines/directory.json` stores classifications and `catalog.json` checked official snapshots. A background refresher reads registered public date data, with a dedicated ICML official adapter for complete milestones. The derived cache lives beside the database in the persistent production data directory, separate from bookmarks and notes. Failed refreshes retain previous good data; list requests do not fetch upstream pages. APIs filter/sort before pagination and link indexed papers through publication-venue evidence.

## ANA-01 background analysis and public reading

The default public workflow is `narrative-v1`, selected by `ANALYSIS_WORKFLOW=narrative`. One model request receives the whole acquired body plus a versioned system instruction and returns four coherent sections in Chinese and English together. The sections are motivation, problem evidence, method and evaluation. Each section uses connected paragraphs; neither a fixed paragraph count nor a minimum character count is a publication rule. Method and evaluation should explain the actual mechanism, experimental setup, comparisons, reported results and limitations rather than repeat the abstract.

`analysis/narrative.py` loads `analysis/policies/narrative.md` into the API system message and includes its hash in cache policy. Paper text stays in the user message as source data. The prompt asks the model to preserve experimental actors, conditions, quantities and uncertainty, and to avoid inventing missing details. It is a writing constraint, not a guarantee of scientific correctness. No model-side access to skill files, development-agent opinions or local model is required.

The response has `sections.problem`, `sections.evidence`, `sections.method` and `sections.validation`. Every section contains nonempty `text_zh` and `text_en`; `source_ids` is optional. The server checks parseable complete JSON and required prose, resolves known source IDs to exact frozen quotations and drops unknown references with private diagnostics. It does not require per-claim `facts`, `checks` or `issues`, compare every number/bound, enforce a language-ratio heuristic or make a second review request. A completed result is marked `review_status=ai_generated`, not scientifically verified.

Acquired complete body text takes priority. Only actual body-retrieval/parsing failure permits a complete acquired abstract fallback, with the reason and scope visible. Model failure never downgrades an available body to an abstract. Missing/excerpt-only material remains unavailable. PDF text extraction does not establish visual understanding of figures or tables. Thinking and SSE remain available; the selected long-request example is 900 seconds. Blank input/output token settings preserve the entire acquired text and omit application output-token parameters, subject to provider/extraction safety bounds. The narrative workflow requires one whole-material input; an explicit cap cannot silently truncate it or add model requests.

The UI renders continuous prose without numbered claim cards or repeated separators, with one collapsed related-source area per section. Legacy fragment citations retain their paragraph mapping. Chinese is the default; switching interface language selects the stored English version while original titles, abstracts and quotations keep their original language. Reading, refresh, reopening and language changes are read-only and never regenerate. Raw responses, usage and failures remain private and persisted. Basic generation progress is 0/1 to 1/1; a timeout, incomplete response or missing required field remains a real failure.

`ANALYSIS_ENABLED` separately controls catalog background analysis and remains off during this development round. The shared daily allowance counts actual public/private model requests, not papers. Started/failed/uncertain requests are not automatically repeated. Existing successful same-material bilingual results remain readable; old failures, model text and billing records are not rewritten or relabeled as success. `ANALYSIS_WORKFLOW=legacy_review` explicitly selects the former strict implementation; `ANALYSIS_AUTO_REVIEW` applies only within that legacy mode.

Acceptance now checks coherent four-section reading, useful method/evaluation explanations, bilingual presentation, truthful material scope, related-source behavior, persistence and zero additional calls on reads. Offline fixtures verify mechanism, not live model prose quality. This revision makes no new paid request; broader live-paper quality evaluation remains pending. Previous source-corrected and cross-model acceptance history is retained in [progress](progress.md); the old mandatory two-call rules are legacy behavior, not the default publication gate.

`materials.select` reads acquired material without network; background preparation may acquire registered HTML/PDF. `automatic` owns public jobs, frozen parts and shared budget dispatch. `narrative.py` owns the new single-call prompt and completion path. The existing `runtime.py`/`pipeline.py` strict two-phase contracts remain for explicitly selected legacy work and historical maintenance. Owner-scoped private excerpts remain in separate tables and are never copied into public reading results.

Public `GET /api/v1/analysis/reading/{id}?language=zh|en` preserves the existing result projection: each localized section has text, available evidence and material metadata. `supported` in a legacy-compatible field schema means available generated prose, not verified scientific support. Public stages include `generating`, `validating_format`, `completed` and `generation_failed` for narrative tasks; old stages remain meaningful on old jobs. Safe public failure codes do not expose provider bodies, keys or internal notes. New model output is rendered as text, never executable HTML.
