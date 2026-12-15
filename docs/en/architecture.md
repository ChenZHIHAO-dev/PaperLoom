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

Ordinary browsing reads the local database. Feed/search filter the full local collection before bounded offset/limit pages and return filtered totals. Search preserves literal keyword behavior and exposes matched metadata fields/snippets; it does not infer method adoption. Pure topic classification uses a bounded public-material cache, excluding user state. Administrators trigger requests or enable persisted rolling schedules against registered sources. The application does not currently load models on the web server; full-text-first analysis uses the acting account's database-backed external API profile. Model environment settings are retired; embeddings and reranking remain future integrations.

## Discovery filtering contract

`GET /api/v1/feed` preserves the existing topic/sort/paging inputs and adds `topics_mode=any|all`, `venue_kind=all|conference|journal|unknown`, repeated `venue` names, `year_from`, `year_to`, `min_citations` and comma-separated `recognitions=best_paper,oral`. Direction selections use the requested any/all rule, venue names and recognition each use OR, and the filter groups intersect before stable ordering and pagination. Recorded source/verified publication years do not fall back to preprint years; unknown counts are distinct from measured zero. Recognition reads dedicated award/presentation fields, never titles, tags or private notes.

`GET /api/v1/feed/filters` reports whole-catalog venue/year choices and metadata coverage without a session, upstream requests or writes. Result items add feature-local `filter_metadata` for recorded citation counts and recognition. The frontend owns filter drafts, applied summaries, empty states and page resets while preserving source-modal drafts and user interests.

## Feature boundaries

| Feature | Frontend directory | Backend directory / responsibility |
| --- | --- | --- |
| Login and sessions | `features/auth` | `auth`: login, logout, sessions and closed registration |
| Discovery and source status | `features/discover` | `feed`: list filters/order; `sources`: adapters, jobs and cache |
| Search | `features/search` | `search`: queries and filters |
| Paper detail | `features/paper` | `papers`: metadata, material scope, curated cards and locators |
| Personal analysis management | `features/analysis`, mounted in My | `analysis`: owner settings, preview/confirm actions, queues, readings and usage |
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

- arXiv first uses the official Atom query API. If unavailable, it uses the registered official `cs.DC` Atom feed. Jobs preserve frozen queries and resumable checkpoints; new configurations share one raw-candidate budget across selected sources. Feed dates are announcement dates; the paper ID provides its first-submission year.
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
| Personal model settings | SQLite `analysis_user_config` | Per-user revision, connection/options, automatic flag and server-only key |
| Analysis ownership | SQLite `analysis_job_owners` | Owner/visibility of full-text jobs; personal results are excluded from anonymous projection |
| Managed actions | SQLite `analysis_managed_tasks`, `analysis_management_secret` | Signed-intent consumption, preparation/queue state and idempotency |
| Material, results and usage | SQLite `paper_fulltexts`, `paper_analysis_*`, `analysis_call_reservations` | Frozen public source material, owned results/attempts and retained request accounting |

Conference events separate abstracts, full papers, notifications, supplementary material and camera-ready dates, including distinct regular/industry tracks. Date-only events keep that precision; unchecked dates remain unknown. Classifications remain versioned; annual dates are refreshed daily with official and community check times kept separate.

## Access and deployment

Guests can browse papers, search and conference dates. Saving, notes and exports require login; source refresh requires an administrator. Registration is closed. Sessions use HttpOnly and SameSite cookies with Secure enabled for HTTPS. Write requests check origins, and private notes are scoped to their owner.

Production now runs an app container through Docker Compose, with Caddy forwarding to host loopback 8091. The image contains backend runtime/source and frontend dist; SQLite uses a separate production volume. The retired native deployment and unit are consolidated in a root-only archive; original paths have been removed. Development uses separate Vite/API services with mounted host source and an independent volume. See [development](development.md) and [deployment](deployment.md).

The server entry point is `/opt/paperloom/README.md`, with active configuration under `docker/` and the native archive under `legacy/`. Docker is system software; the engine and current containerd store manage image/container data under `/var/lib/docker/` and `/var/lib/containerd/`. The production volume mounts at `/data/`. Production runs one app container; local development uses Vite/API containers. See [deployment directories](deployment.md#architecture-and-directories) for paths and inspection commands.

A small CPU host can provide the web/API/database entry. Future model services can run elsewhere through explicit interfaces. Measure data size, concurrent writes, job waiting time and model cost before replacing the database or execution model.

Administrator/source credentials are injected by the operator; personal model profiles and keys live only in the private server database, and keys are never returned by configuration GETs. Databases, local logs, caches and personal configuration stay outside Git; shared `AGENTS.md`, code and public design documentation are version-controlled.

New ingestion configurations use strict integer `max_candidates`, default 150 and range 1–2000, for the total raw candidates handled by one run/resume across selected sources. Page turns rotate between sources; duplicates, filters and invalid records consume the candidate budget. A frozen native cursor page is indivisible, so a run can finish below the cap without dropping a page tail. Old frozen jobs and stored schedules retain `page_size`/`max_pages`, their keys and checkpoints; an explicit new Start/Save adopts the global allowance. Candidate/page limits do not change watermark query identity.

Optional ingestion `max_new_papers` accepts integers from 1 to 10000. Null preserves unlimited behavior and legacy job hashes; the field is excluded from watermark scope keys. It independently counts only new canonical papers across sources and continuations of the same cycle. A partially committed page retains its cursor. A `limited` job does not receive one-minute continuation, including after a provider error; it waits for the saved interval. The next job resets the new-paper allowance and carries `continuation_from_job_id`, frozen dates, checkpoints and finite catalog snapshots forward, preserving the unprocessed page tail.

Publication verification has its own `publication_check_schedule` flag and retry-day policy, independent of `source_schedule`. Collection completion only releases its lease. The idle scheduler checks the independent flag before queueing and again before an automatic callback starts; manual checks bypass that flag but retain per-paper/provider deadlines. Pending record deadlines migrate to seven days from their last check; interval saves reschedule only pending results.

## Conference data and refresh

`deadlines/directory.json` stores classifications and `catalog.json` checked official snapshots. A background refresher reads registered public date data, with a dedicated ICML official adapter for complete milestones. The derived cache lives beside the database in the persistent production data directory, separate from bookmarks and notes. Failed refreshes retain previous good data; list requests do not fetch upstream pages. APIs filter/sort before pagination and link indexed papers through publication-venue evidence.

## ANA-01 background analysis and public reading

The `narrative-v1` engine sends one complete-material request and generates motivation, problem evidence, method and evaluation in Chinese and English together. Each section uses connected paragraphs, with no fixed paragraph/character quota. The system instruction asks for actual mechanisms, experimental actors/conditions, comparisons, reported findings and limitations; it guides writing without proving scientific correctness.

`analysis/narrative.py` loads `analysis/policies/narrative.md` into the actual system message and hashes its content into policy identity. Paper text stays in the user message as untrusted source data. The deployment needs a model API and the backend, not a development agent or model access to skill files.

The response has `sections.problem`, `sections.evidence`, `sections.method` and `sections.validation`, each with nonempty `text_zh`/`text_en` and optional `source_ids`. Basic checks require complete JSON and required prose. Known source IDs resolve to exact frozen quotations; unknown IDs are dropped with private diagnostics. There is no mandatory second review or numerical/semantic publication gate. A successful result is `review_status=ai_generated`; historical labels remain meaningful only for their original records.

Complete body text takes priority. Only actual body acquisition/parsing failure permits complete acquired abstract fallback, with truthful scope/reason metadata. A model failure cannot downgrade an available body; missing/excerpt-only material remains unavailable. The request includes all acquired text without silent truncation or extra split calls. Provider context/output limits and extraction/transport safety bounds still apply. PDF text extraction does not establish visual figure/table reading.

`materials` selects available material without network during reads; confirmed background preparation may retrieve registered HTML/PDF. `automatic` runs the single-request engine, `management` handles controlled task preparation, and `control_settings` supplies that owner's database configuration. `provider`/`streaming` handle personal protocol options; `source_references` resolves source locators. Old successful/failed rows and charges stay readable as data without the retired execution/repair modules.

`GET /api/v1/analysis/reading/{id}?language=zh|en` is read-only. It prefers the signed-in owner's applicable success and retains it while a replacement waits or fails. If no success exists, the owner can see pending preparation, queue, budget-wait or cancelled state even before an actual provider job exists. Guests and other users receive only eligible historical shared results. Reading, refresh, reopening and language changes never generate, translate, prepare network material or write queues/ledgers.

The UI renders continuous prose, with one collapsed related-source region per section and compatible mappings for old fragment references. Original titles, abstracts and quotations retain their language. Stored provenance remains intact although visible scope/generation disclaimers and repeated abstract buttons were removed as requested. Complete output is persisted before display; partial streams, provider bodies and reasoning are not displayed. Progress and fixed safe failures reflect the actual one-request path.

## Personal model/task management

All `/api/v1/analysis/manage` routes require a session and derive ownership from it, including administrators. `analysis_user_config` is the only runtime source for model settings; no account inherits deployment model credentials. New accounts have blank URL/model/key, automatic analysis off, daily allowance 20, timeout 900 seconds, streaming on, thinking unset, `json_object` mode, no output cap, optional cap field `max_completion_tokens` and blank model proxy.

Configuration GET returns `has_api_key`, never the key. Blank key input retains it, while explicit clearing removes it. Saving uses `expected_revision`, preserves the automatic flag and applies immediately without environment edits or container recreation. Personal advanced settings own output-token parameter naming and the model-only proxy; model requests do not inherit system proxies. Keep SQLite, sidecars and backups private because they contain credentials and user records.

| API suffix | Method | Contract |
| --- | --- | --- |
| `/overview` | GET | Own allowance, switch, today’s distinct successful papers and task-group counts |
| `/events` | GET (SSE) | Own resource versions on relevant changes; session-bound, read-only |
| `/config` | GET / PUT | Own sanitized settings/allowance; revision-checked save and fixed validation errors |
| `/automation` | POST | Own persisted enabled flag, independent of drafts and other automatic services |
| `/tasks` | GET | Own pagination by scope/status/title or ID/UTC creation dates |
| `/tasks/{scope}/{job_id}` | GET | Own safe task metadata, progress and actual request usage; no raw input/provider body |
| `/papers` | GET | Search indexed public metadata without material preparation |
| `/actions/preview` | POST | No-download, no-model generate/regenerate/cancel intent, valid for ten minutes |
| `/actions/confirm` | POST | Revalidate owner/configuration/material or task snapshot/budget; idempotent intent consumption |
| `/usage` | GET | Own UTC-range request/token totals by day/model and selected scope |

List and usage scopes are `all`, `personal` and `private`, always for the current owner. New full-text jobs use `paper_analysis_jobs` with `analysis_job_owners.visibility=personal`; shared identity/material does not authorize another user's cache or key. Historical public rows retain public visibility, and their `shared` attribution to the original maintainer is only for historical accounting. Historical excerpt records remain in owner-scoped `analysis_jobs`.

Confirmed generation prepares complete material asynchronously and then dispatches one bilingual request. Regeneration creates an audited task instead of replacing old text or erasing spend. Cancel only `queued`, `budget_wait` and pre-model `preparing` work; a running call is not cancellable. The worker rechecks cancellation and allowance before dispatch. Unused previews expire or become stale after configuration/snapshot edits; repeated confirmation of an already consumed preview returns the original task. Allowance/switch edits preserve confirmed manual work; provider/material changes require fresh authorization.

A bounded executor and periodic scheduler process confirmed manual work and enabled users' automatic batches. Enabling personal automation scans catalog papers not yet processed for that owner; disabling prevents new automatic task creation. Manual confirmed tasks still run with automation off, independently of collection and publication verification. Failed or uncertain sent attempts never receive an automatic fresh request.

Usage prefers actual attempt records and never adds the same request again from cached result or ledger fallback. No-network seeds are excluded; missing token usage is unknown, not zero. Daily reservations and actual requests are owner-scoped by UTC midnight (08:00 Beijing), with started/failed/uncertain sent requests retained and only unsent reservations releasable. Preview and normal reading do not reserve or spend requests; no monetary estimate is invented.

`config_migration` is an explicit one-time upgrade tool for old environment configuration, not a startup hook. It preserves personal overrides, switches and ledgers, applying only intentional changes. New installations configure the UI directly. See [development](development.md#ana-01-model-configuration) and [deployment](deployment.md#analysis-runtime-configuration) for configuration and upgrade procedures.

### Owner-scoped management change stream

`GET /analysis/manage/overview` supplies the compact allowance, automation, successful-distinct-paper count and task-group summary. `GET /analysis/manage/tasks` supports group filtering before pagination; group navigation counts respect scope/search/date and ignore the chosen group/status.

`GET /analysis/manage/events` sends opaque overview/config/tasks/usage version strings on connection and relevant changes. Heartbeats contain no data. The server checks only owner-scoped database metadata; it never invokes model execution from these reads. Sessions are rechecked while streaming; expiration/revocation ends the stream. The client invalidates only changed sections, fetches dialogs on demand and closes streams/requests on account changes. There is no timed client polling. Today counts successful real work by distinct canonical paper and UTC completion day, excluding cache/preview/no-network reuse.
