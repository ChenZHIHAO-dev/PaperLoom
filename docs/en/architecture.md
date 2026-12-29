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
| Login and sessions | `features/auth` | `auth`: login, logout, sessions and reader registration |
| Discovery and source status | `features/discover` | `feed`: list filters/order; `sources`: adapters, jobs and cache |
| Search | `features/search` | `search`: queries and filters |
| Paper detail | `features/paper` | `papers`: metadata, material scope, curated cards and locators |
| In-app reader | `features/reader` | `reader`: originals, reading position, annotations, links to owner uploads and personal translation |
| Personal analysis management | `features/analysis`, mounted in My | `analysis`: owner settings, preview/confirm actions, queues, readings and usage |
| AI chat | `features/chat` | `chat`: private conversations, frozen optional paper context and single-request turns; shared personal profile/accounting |
| Personal library | `features/library`, notes in detail | `library`: cloud bookmarks and owner-only PDF records |
| My and preferences | `features/settings` | The UI stores language/theme/interests locally; `topics` also exposes a preference API |
| Conferences | `features/deadlines` | `deadlines`: CCF directory, daily date cache, official adapters, state and pagination |
| Citation export | Saved/detail entry points | `export`: BibTeX and RIS |

Frontend paths are relative to `frontend/src/`; backend paths are relative to `backend/app/`. The entry composes routes and layout. Feature forms, validation, request state and styling stay within their feature. Shared infrastructure provides transport, types, security primitives, database connections and stable visual controls.

## Acquisition and reading records

The reader reuses validation and request pacing for registered open sources. A same-origin endpoint supplies PDF bytes to the bundled PDF.js viewer. HTML bodies render as structured text. Public documents can share a cache. Uploads and links follow session ownership. Positions and annotations are keyed by account, paper and content version. A linked upload supplies its own context for personal analysis and chat.

Reader translation uses the currently displayed version. Explicit page/block, whole-material and selected-text jobs run in a bounded executor and reuse the personal model profile and request ledger. Acquired text is divided by actual PDF page or HTML source block. Only readable, uncached units enter a whole-material request. The format check requires one nonempty translation per submitted unit. Missing text is tracked separately. Cache entries are keyed by owner, target, original version, language and page. Selected text uses the same version guard and idempotent request contract. Opening and navigating read the cache without creating work. Translation tokens are accounted for separately from analyzed-paper counts. The non-modal Translation panel preserves the selection and page workflows independently and suspends hidden reads. Valid math notation is typeset in the client. If a saved standalone numbered formula exactly matches the original PDF text and a unique glyph region, a bounded read-only renderer shows the original equation pixels on demand, without a model request or a change to stored translations.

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
| Uploaded personal PDFs | SQLite `local_library_papers` | Original bytes and editable metadata scoped to the signed-in owner. Duplicate detection uses the file SHA-256 per owner. |
| Schedule | SQLite `source_schedule` | Enabled state, rolling scope, next/last runs and short dispatch leases |
| Publication links | SQLite `publication_*` tables | Bibliographic identity evidence, publication year, retry cache and batch state |
| Source state, cache and jobs | SQLite `source_*` tables | Outcomes, cache validators, job state and failures |
| Preference API | SQLite `preferences` | Backend API exists; the current UI still stores interests on the device |
| Language, theme and UI interests | Browser localStorage | Device-level interface preferences |
| Conference dates | `deadlines/directory.json` owns CCF classification and `catalog.json` checked official snapshots. `official.py` and `icml.py` read fixed official sources; `service.py` persists and merges provider caches. Editorial tags remain separate from CCF fields. Community matching prioritizes field identity and only falls back when both sides are unique. Valid editions/tracks keep their year; meeting ranges are structured only when unambiguous. Server filtering, eligibility/follow priority and ordering precede pagination. `calendar.py` exports public single-venue or specified-ID calendars without accessing private papers or model settings. Following and view preferences stay in device browser storage.
| Curated reading cards | `papers/reading_cards.json` | Reviewed fields and locators applied to matching reading records |
| Personal model settings | SQLite `analysis_user_config` | Per-user revision, connection/options, automatic flag and server-only key |
| Analysis ownership | SQLite `analysis_job_owners` | Owner/visibility of full-text jobs; personal results are excluded from anonymous projection |
| Managed actions | SQLite `analysis_managed_tasks`, `analysis_management_secret` | Signed-intent consumption, preparation/queue state and idempotency |
| Material, results and usage | SQLite `paper_fulltexts`, `paper_analysis_*`, `analysis_call_reservations` | Frozen public source material, owned results/attempts and retained request accounting |
| AI conversations and turns | SQLite `chat_conversations`, `chat_turns` | Owner-isolated history/context, turn status, submission identity and request/token metadata |

Conference events separate abstracts, full papers, notifications, supplementary material and camera-ready dates, including distinct regular/industry tracks. Date-only events keep that precision; unchecked dates remain unknown. Classifications remain versioned; annual dates are refreshed daily with official and community check times kept separate.

## Access and deployment

Guests can browse papers, search and conference dates. Saving, notes and exports require login; source refresh requires an administrator. Self-service registration creates reader accounts and starts a session. The deployment can disable new registrations. Usernames are unique without regard to ASCII case. Personal provider connections for readers resolve to public addresses. Sessions use HttpOnly and SameSite cookies with Secure enabled for HTTPS. Write requests check origins, and private notes are scoped to their owner.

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
| `/automation` | POST | Legacy setting persistence only. No catalog dispatch. |
| `/tasks` | GET | Own pagination by scope/status/title or ID/UTC creation dates |
| `/tasks/{scope}/{job_id}` | GET | Own safe task metadata, progress and actual request usage; no raw input/provider body |
| `/papers` | GET | Search indexed public metadata without material preparation |
| `/actions/preview` | POST | No-download, no-model generate/regenerate/cancel intent, valid for ten minutes |
| `/actions/confirm` | POST | Revalidate owner/configuration/material or task snapshot/budget; idempotent intent consumption |
| `/usage` | GET | Own UTC-range request/token totals by day/model and selected scope |

Task-list scopes are `all`, `personal` and `private`, always for the current owner. Usage additionally supports `chat`; its `all` scope includes chat without treating conversations as four-section analysis tasks. New full-text jobs use `paper_analysis_jobs` with `analysis_job_owners.visibility=personal`; shared identity/material does not authorize another user's cache or key. Historical public rows retain public visibility, and their `shared` attribution to the original maintainer is only for historical accounting. Historical excerpt records remain in owner-scoped `analysis_jobs`.

Confirmed generation prepares complete material asynchronously and then dispatches one bilingual request. Regeneration creates an audited task instead of replacing old text or erasing spend. Cancel only `queued`, `budget_wait` and pre-model `preparing` work; a running call is not cancellable. The worker rechecks cancellation and allowance before dispatch. Unused previews expire or become stale after configuration/snapshot edits; repeated confirmation of an already consumed preview returns the original task. Allowance/switch edits preserve confirmed manual work; provider/material changes require fresh authorization.

The scheduler processes confirmed manual work independently of collection and publication verification. Legacy flags cannot trigger a catalog scan or redispatch an uncertain request.

Usage prefers actual attempt records and never adds the same request again from cached result or ledger fallback. No-network seeds are excluded; missing token usage is unknown, not zero. Daily reservations and actual requests are owner-scoped by UTC midnight (08:00 Beijing), with started/failed/uncertain sent requests retained and only unsent reservations releasable. Preview and normal reading do not reserve or spend requests; no monetary estimate is invented.

`config_migration` is an explicit one-time upgrade tool for old environment configuration, not a startup hook. It preserves personal overrides, switches and ledgers, applying only intentional changes. New installations configure the UI directly. See [development](development.md#ana-01-model-configuration) and [deployment](deployment.md#analysis-runtime-configuration) for configuration and upgrade procedures.

### Owner-scoped management change stream

`GET /analysis/manage/overview` supplies the compact allowance, automation, successful-distinct-paper count and task-group summary. `GET /analysis/manage/tasks` supports group filtering before pagination; group navigation counts respect scope/search/date and ignore the chosen group/status.

`GET /analysis/manage/events` sends opaque overview/config/tasks/usage version strings on connection and relevant changes. Heartbeats contain no data. The server checks only owner-scoped database metadata; it never invokes model execution from these reads. Sessions are rechecked while streaming; expiration/revocation ends the stream. The client invalidates only changed sections, fetches dialogs on demand and closes streams/requests on account changes. There is no timed client polling. Today counts successful real work by distinct canonical paper and UTC completion day, excluding cache/preview/no-network reuse.

## Private text, image and document conversations

The independent `/api/v1/chat` API authenticates every status, paper-search, conversation, turn and event operation against the session owner. Administrators have no cross-owner exception. `chat_conversations` stores the selected paper, title and frozen context; `chat_turns` stores user/assistant text, language, model, status, usage, safe failure code, configuration fingerprint and idempotent request identity. A conversation can use no paper or one fixed paper; changing paper means a new conversation.

| Chat API suffix | Method | Contract |
| --- | --- | --- |
| `/status`, `/papers` | GET | Own readiness/allowance and indexed paper search; no material preparation |
| `/documents` | POST | Bounded owner-only PDF/TXT/Markdown/DOCX extraction; no model work |
| `/documents/{id}` | GET / DELETE | Private extracted-text preview or deletion of an unbound draft |
| `/conversations` | GET / POST | List own history or create a direct/single-paper conversation without a model request |
| `/conversations/{id}` | GET / PATCH / DELETE | Private reads; revision-checked rename; delete inactive content while retaining accounting |
| `/conversations/{id}/turns` | POST | Authorize one request with an idempotent submission ID |
| `/conversations/{id}/turns/{turn_id}/cancel` | POST | Cancel only queued/preparing work before dispatch |
| `/conversations/{id}/events` | GET (SSE) | Read-only persisted snapshots with bounded 30-second connections |

Status, paper search, conversation creation/reads and event streams never invoke a provider or prepare network material. The first paper-backed send prepares complete acquired body text with complete-abstract fallback only after actual retrieval/parsing failure, then freezes the text/version/range for later turns. Later requests include the same material and every prior question/visible answer, including retained partial text, without silent truncation or automatic summarization calls. Existing extraction bounds of 250,000 characters/100 PDF pages apply; questions above 12,000 characters, more than 100 turns or a history/request above the 1,000,000-character transport bound are explicitly rejected. Provider context limits remain independent.

The chat provider uses `chat/policy.md` and free-text output, not narrative-v1's bilingual JSON schema. It reuses the owner's database-backed connection, key, thinking/streaming/timeout, optional output cap and model proxy. Each send uses the selected language; changing the interface language does not rewrite earlier messages. Streaming exposes assistant text and status, never hidden reasoning or credentials; saved state remains readable after disconnection.

Daily reservations and actual calls share the owner's UTC allowance with paper analysis. Chat usage is attributed separately, counted once and excluded from today's distinct analyzed-paper metric. Repeating the same submission identity/payload after an unknown network outcome returns its original turn; failures and restarts do not automatically resend, and unfinished work becomes interrupted. Only unsent queued/preparing work can be cancelled and release unused reservations. A running call cannot be cancelled; deleting an active conversation returns a conflict. Inactive deletion clears message/context text but retains usage/accounting metadata.

Default titles combine a short paper name and first question, using Paper discussion when empty, without a naming model call. PATCH takes `title` and `expected_title_revision` and returns an incremented `title_revision`. A `chat_title_conflict` preserves the UI draft. Titles use 1–120 characters without newlines/control characters; renaming remains available during generation.

### Image assets and paper page images

`POST /api/v1/vision/uploads` accepts a raw File, not multipart, with image Content-Type and encoded X-Filename. Static PNG/JPEG/WebP only, at most 8 MiB raw and four per turn. The server validates actual type, corrects orientation, strips metadata and normalizes to a 2048-pixel longest edge and 2 MiB maximum. `GET /api/v1/vision/assets/{id}` checks owner or authorized task references. `DELETE /api/v1/vision/uploads/{id}` removes only an owner's unbound upload, returning `image_in_use` for bound assets. Uploads, previews and unused-image removal make no model call.

SQLite `vision_assets` stores normalized bytes and `paper_visual_cache` bounded source manifests. `chat_turn_images`, `chat_paper_images` and `analysis_job_images` bind images to turns/conversations/readings. Send text may be empty, but text and `image_ids` cannot both be empty. The complete request retains all text/image history, bounded by 24 images/16 MiB binary image data and a separate 32 MiB JSON limit. Excess fails explicitly without truncation or summarization calls. Unknown-send retries retain original `request_id`, text, images, language and revision.

Personal `read_paper_figures` defaults true and is captured for new work; direct uploads are independent. `analysis/visuals.py` prepares at most eight actual whole-PDF-page images for chat and four-section readings while complete acquired text retains priority. Image preparation cannot replace an available body. Material obeys registered URLs and paper identity checks and is not limited to arXiv. A material-only check acquired KPerfIR's official USENIX PDF (17 pages, 84,393 text characters) and eight page images with no failed render or model call. This single sample does not establish full-text coverage for every source.

`VisualManifest` retains status, images, total_pages, candidate_pages, selected_pages, omitted_pages, failed_pages, reason, source_url and parser_version; all `*_pages` are one-based page arrays. `omitted_pages` lists unselected candidate pages, not every page without an image; only pages with actual image assets belong to visual input. `Conversation.material.visuals` is current frozen context and `Turn.visuals` that turn's actual input. Readings use their own `result.visuals`/`job.visuals`; legacy null never becomes image input. New sends in old text conversations may prepare images, while adopted images remain in complete subsequent context. Old successful results are not regenerated automatically.

Text and image pixels share the same provider request without another automatic model call. `image_input` describes program support, not verified model/proxy compatibility. `provider_image_not_supported` fails the request without a text-only resend. Omitted/failed pages remain visible; supplying page images does not establish correct understanding of every figure. Web and multi-paper retrieval remain unfinished; this zero-paid-call increment does not establish live visual compatibility or answer quality.

## Chat reply presentation

The feature-owned ChatAnswer boundary lazily loads ChatMarkdown (react-markdown, remark-gfm/math and rehype-katex). Source HTML is skipped, remote Markdown images become alt text, links use a safe protocol policy and KaTeX trust is disabled. Raw assistant text remains the persisted/copy source; rendering has no server/model side effects. ResizeObserver follows changing content only when pinned to the bottom.

The reverted chat uses its original frozen-context message contract; no citation registry, evidence endpoint or locator prompt remains. The source-math renderer belongs to the paper reading feature and changes display only: literal source prose, trusted math AST rendering with untrusted HTML disabled, bounded KaTeX and readable invalid-input fallback. No model, extraction, database rewrite or new source mapping is performed. App owns the desktop navigation boolean; changing layout preserves mounted feature state and drafts.


## Uploaded document contract

`chat_documents` stores owner-only immutable raw bytes, extracted text and safe metadata. `chat_turn_documents` binds ordered IDs in the same transaction as turn creation/reservation. POST receives raw File bytes and an encoded filename; accept readable PDF, UTF-8 TXT/Markdown and DOCX, at most four per turn, 10 MiB raw/200,000 extracted characters each. Encrypted, malformed, empty and over-limit files fail without truncation or implicit OCR. DOCX ZIP/XML and PDF pages/streams have bounded parsing. Owner storage counts raw plus UTF-8 text (256 MiB total; unused drafts 64 MiB/100 files). Transcripts/events expose metadata only; explicit authenticated preview returns text with no-store. Full attached text and every previous turn document are untrusted user material under the existing complete-history budget. Unknown-send retries retain document IDs/order, empty document lists preserve legacy request identity, and deletion removes unreferenced content without resetting charges. Upload/detail/delete never reserve or call models.

Conference sharing uses planningLocation.ts for module parameters while retaining the global view=deadlines route. Public GET /api/v1/deadlines/{venue_id} reads details independently. PlanningTimezone supplies display choices to cards/table/details without rewriting source events. timelineData.ts owns pure date/lane calculations and VenueTimeline.tsx renders the current page. The backend applies quick filters and counts coverage after selecting the view scope but before further filters.

ConferenceControls owns the compact controls; DeadlineSyncStatus owns the chip, role-aware dialog and bounded status reads, with feedback helpers tested in syncState.ts. Backend sync_status exposes whitelisted states, valid timestamps and error categories for four fixed providers while retaining last-good snapshots. Mini timelines anchor to a real submission node from the same edition/track rather than composing different rounds.

## Featured paper cards

- Discover uses `GET /api/v1/cards?scope=published`, filtering by topic and query before sorting by `sort=newest|oldest` and paging. Papers uses the public catalog. Collection never publishes posts. My space requests `scope=mine` with a status filter and the server resolves ownership from the session. Write checks the signed-in author’s existing post by canonical or alias `paper_id`. The legacy `scope=candidate` API remains available.
- `paper_cards` holds card ID, author, status, content and an optional catalog link. Bookmarks and BibTeX use the linked bibliography when available, otherwise the card ID without invented authors. Unpublished cards and images are author-only. Normalized figures live in SQLite `card_images`. Plan disk space for the volume and backups as figures accumulate.
- `/cards/preferences` stores personal shortcuts. Markdown splits locally. Explicit `POST /api/v1/cards/assist` uses a single note or source with the caller's provider and request allowance. It returns editable text without publishing. Questions use a card-specific context including titles, commentary and available material.

The standalone composer accepts `?compose=new`, `?compose=source:<paper ID>` or a card ID. A single assist request uses `action=draft|summary|format`. The editor stages the result until the author chooses to insert or replace it. A Vite allowlist serves Vditor scripts, styles, languages, KaTeX fonts and syntax highlighting from the locked npm package under `/vditor/` and emits `dist/vditor/` for the production image. No writes to the read-only public mount are required. Editor caching is disabled. The `markdown` field takes precedence over legacy sections. The API validates `image_order` as an exact permutation of retained and new images.
