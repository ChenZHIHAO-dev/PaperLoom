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

Open **http://127.0.0.1:5173**. The backend/OpenAPI is **http://127.0.0.1:8091/docs**. Sign in with the configured administrator for collection maintenance. For personal features, register a reader account through the sign-in dialog. Each developer keeps a private environment file and local data volume. Real configuration stays out of Git.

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

## Source candidate budget contract

New collection payloads use `max_candidates`: a strict integer from 1 to 2000, default 150. It caps raw candidates across every selected source for one run/resume; duplicates, filters and invalid records count. Native pages rotate between sources. An indivisible frozen cursor page, including Crossref's, may leave unused allowance rather than skip its tail. `max_new_papers` separately counts new canonical papers across the same collection cycle and its continuations.

Do not silently rewrite old `page_size`/`max_pages` payloads. Reading a frozen job or stored schedule preserves its legacy keys and checkpoints; explicit new Start/Save adopts the global budget. Public `max_candidates: null` is invalid; internal legacy mode omits the field when serializing. Global job keys exclude obsolete page settings, and candidate limits stay outside the watermark scope key. Cover these boundaries in `tests/test_source_candidate_limit.py`, alongside adapter and unified-scope regressions.

## ANA-01 model configuration

Use My → Paper analysis & tasks to save your own API base URL, model, key and daily request allowance. The persistent database is the only runtime source for model settings. Saving applies immediately, preserves the automatic switch and makes no model request; no environment edit or container recreation is needed. Each account, including administrators, sees only its own configuration, jobs and usage. Configuration GET returns `has_api_key`, never the key; a blank key field retains the saved key and explicit clearing removes it.

| New account setting | Default |
| --- | --- |
| API base URL / model / key | Blank; configure in My |
| Automatic analysis | Off |
| Daily request allowance | 20, per UTC day |
| Request timeout / streaming | 900 seconds / on |
| Thinking | Unspecified; provider default |
| JSON mode | `json_object` |
| Output token cap | Unset; omit application token-limit fields |
| Automatic paper figures | On by default, `read_paper_figures=true`; captured for new chat/reading work |
| Output cap parameter / model proxy | `max_completion_tokens` / blank, in personal advanced settings |

The adapter appends `/chat/completions` to the configured base URL. Set provider-specific thinking, JSON mode, streaming, timeout and an optional output cap through the same personal UI. The advanced output parameter can be `max_completion_tokens` or `max_tokens`; an unset cap sends neither. The model-only proxy does not inherit system proxies. Paper input uses all acquired text with no user truncation option; provider context/output limits and extraction/transport safety bounds still apply.

Personal automation is independent of source collection and publication verification. Enabling it permits bounded background analysis for that owner; disabling stops new automatic task creation. Confirmed manual work can run while automatic analysis is off. Changes to a saved API profile affect subsequent dispatch; provider/material changes require a new authorized preview, while allowance/switch edits preserve already confirmed manual work.

The allowance counts the owner's actual requests and unsent reservations by UTC day, resetting the day at 08:00 Beijing time. It is not a monetary or per-paper cap. A normal narrative task uses one request for both languages. Started, failed and uncertain sent requests remain counted; increasing the limit or reopening a page never clears the ledger or automatically retries failures.

## One-paper API run and cost control

For a controlled test, keep personal automation off and use the UI paper picker. Preview generate/regenerate without downloading material, reserving budget or calling a model, then confirm within ten minutes. Confirmation is owner-bound and idempotent. The worker acquires complete body text first; only body retrieval/parsing failure permits a complete acquired abstract fallback, with its actual reason retained. A model failure cannot downgrade available body text to an abstract.

One request generates connected motivation, problem evidence, method and evaluation in Chinese and English. The actual system policy is `backend/app/analysis/policies/narrative.md`, loaded by `narrative.py`; the model does not independently read repository skills. The server checks complete JSON and nonempty required prose, resolving optional valid source IDs and dropping unknown references. These checks do not establish scientific correctness.

Check progress, safe failure reasons and persisted results in the task list. Cancel only queued, budget-waiting or preparing work before a model request starts. Running requests cannot be cancelled; regeneration preserves old tasks/charges and the previous successful reading until a replacement succeeds. Retry a failed or interrupted attempt only through a new controlled action within the user's authorized scope.

Reading GET, refresh, reopening and language changes read the saved bilingual result without extra model calls or material preparation. Original titles, abstracts and quotations retain their language. The page renders connected prose and one collapsed related-source area per section, preserving old paragraph associations. Stored material provenance remains available although the requested reading UI omits the scope/generation disclaimers and repeated abstract buttons.

## Upgrade from model environment configuration

Fresh deployments need no migration: configure personal settings in My. An existing deployment must first make the new upgrade tool available while retaining its old environment values and original mounted, initialized database. Preview without writes:

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.config_migration
```

Review the count-only report, then explicitly apply with a new private backup path:

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.config_migration --apply --backup /data/analysis-config-before.sqlite3
```

The tool freezes effective old defaults for existing accounts. Explicit personal fields, cleared keys and automatic switches win; only the original administrator can inherit their old connection/key/proxy in this one-time migration. It does not enable a closed personal switch, create tasks or call a network service. Changed profiles increment their revision; unchanged profiles are not rewritten. Invalid configuration fails with a fixed error without revealing its values. Backups contain private credentials and must stay private.

After a successful apply, remove every `ANALYSIS_*` entry from the private `.env.local`, retaining administrator, database, deployment, source and conference settings. Recreate the backend runtime without removing data volumes:

```sh
docker compose -f compose.dev.yaml up -d --no-deps --force-recreate backend
```

Use `docker-compose` where standalone Compose is installed. See [deployment](deployment.md#analysis-runtime-configuration) for the production `app` service and image preparation. This tool is never run automatically by application startup; leaving obsolete model variables in the environment does not configure the current runtime.

## Personal management and filter regression checks

Management APIs are documented in [architecture](architecture.md#personal-modeltask-management). Exercise account switching, key retention/clear, configuration revisions, personal advanced settings, independent automation, preview expiry/staleness, duplicate confirmation, pending cancellation and dispatch races, running-call rejection, per-user allowance reservation and safe failures with offline providers. Confirm allowance/switch edits preserve confirmed work, a lowered cap is checked again before dispatch, and existing successful readings survive replacement. Administrators and ordinary users follow the same ownership boundary.

Usage tests cover actual-attempt precedence, failed/partial/unknown usage, no-network seeds, historical fallback, UTC range/model/day totals and account isolation. Do not sum streaming cumulative chunks or count cached results as another request. Keep keys, raw material/provider payloads and reasoning out of ordinary responses and browser storage. Reading pending/cancelled states and repeated Chinese/English GETs must not write queues or ledgers.

For discovery, apply any/all topics, venue type/name, formal year and recorded citation/recognition filters before pagination. Check unknown versus zero, explicit award evidence, out-of-range pages, clear/apply/reset, interest preservation and source-modal drafts. `/feed/filters` returns read-only catalog-wide options and coverage; do not fabricate metadata or call external services to fill an empty result.

Run focused backend tests, the production frontend build and desktop/mobile language/theme flows. Offline tests do not authorize a paid experiment. Record exact integrated outcomes in the shared progress source; mechanism checks do not demonstrate broad live-paper quality.

## AI chat and vision regression boundary

Chat reuses the owner's saved model profile and UTC request allowance; do not add model environment fields or a separate chat credential store. Its free-text policy is independent of the narrative JSON contract. Test direct chat and first-send complete-body preparation/complete-abstract fallback, frozen paper/version reuse, complete history transmission and explicit size-limit errors. Creation, paper lookup, history reads, refresh, event reconnection and language changes must make no model/material request or new reservation.

Use offline providers to check streaming text without reasoning, persistent partial/final state, safe failures, owner/session isolation including administrators, and account-switch cleanup. Verify duplicate request IDs/payloads after unknown network outcomes, changed-payload conflicts, no automatic retry after provider failure/restart, cancellation only before dispatch, active-delete conflicts and inactive text clearing with retained accounting. Chat and analysis must compete atomically for the same daily allowance; `scope=chat` usage counts actual requests once, unknown tokens stay unknown, and chat does not add analyzed papers. Cover 12,000-character questions, 100-turn and 1,000,000-character history/request bounds without silently truncating or starting summarization calls.

Upload regression uses raw File bodies, MIME and encoded filenames. Cover PNG/JPEG/WebP, 8 MiB raw/four per turn, 2 MiB/2048-pixel normalization, actual-type/animation rejection, private previews/enlargement, unbound removal/bound 409, draft retention on 413/415, image-only questions, complete image history and abort/file/URL cleanup on owner changes. Requests allow 24 images/16 MiB binary plus a separate 32 MiB JSON bound; excess must not drop history or add summarization calls.

`read_paper_figures` defaults true and is captured for new work. Disabling neither blocks uploads nor regenerates old results or removes adopted conversation images. Chat and four-section readings can include at most eight actual whole-PDF-page images. Synthetic manifests cover candidate/selected/omitted/failed one-based pages, disabled/partial/unavailable states and renderer failure. Check each turn/result's own manifest, never the current preference or fresh material cache. Registered paths are not limited to arXiv. The material-only KPerfIR check acquired its official USENIX 17-page PDF, 84,393 body characters and eight actual page images with zero model calls; metadata or synthetic tests alone would not establish this result. Model visual compatibility and answer quality require a separate authorized model test.

Explicit unknown-network retries retain original `request_id`, text, `image_ids`, language and revision; editing images changes the payload. `provider_image_not_supported` must not trigger a text-only resend. Rename checks cover `title_revision`/`expected_title_revision`, 1–120 characters, retained conflict drafts, changes during generation and deterministic short defaults. Uploads/naming make zero model calls.

Inspect 1440/390, both languages/themes, equal-height desktop history/long titles without horizontal scrolling, five-item navigation, copy, composer/nested-image-dialog focus, owner cleanup and actual coverage. Web tools, multi-paper retrieval and broader scientific Q&A remain unfinished. Program image support does not prove current model/proxy compatibility. This increment makes zero paid calls; live image compatibility/content quality remain untested. Record actual checks in progress.

## Chat reply presentation

For chat rendering changes, build the frontend and inspect Chinese/English, light/dark and desktop/mobile. Cover existing replies, partial streamed Markdown/math, invalid equations, wide tables/code/inline math, bottom pinning versus reading earlier text, original-source copy, per-answer footnotes and loader failure. Assert no raw HTML execution, remote Markdown image request, API write or model call.

For this rollback/UI increment verify that the evidence endpoint/module/client entry are absent and original chat context is restored without deleting records. Check source-quote plain prose, the standalone naked TeX equation, explicit math delimiters, invalid formulas, safe HTML, short-script visibility and wide-math containment. Inspect desktop/mobile, language/theme, input metadata geometry, answer height, retained uploads/history, sidebar focus/storage, draft preservation and zero business/model writes. Do not regenerate readings to test presentation.

For sidebar/header layout changes, check the expanded header and 56px restore rail at desktop breakpoints, navigation focus exclusion while collapsed, saved device state and the unchanged mobile dock. Chat's title/model/allowance/actions form one wrapping toolbar; use remaining workspace height for equal-height history and conversation. Inspect long model names, narrow tablets, short viewports and bilingual themes. Toggle/resize must preserve unsent text, earlier-message scroll position and existing streams without reads or model submissions.


## Embedded composer and documents

Verify Enter sends once, Shift+Enter preserves a newline, IME composition/keyCode229 and held/modified keys do not submit, and uncertain sends require an explicit retry arrow with identical document/image IDs. Check embedded 44px plus/send controls, bounded auto-grow, no counter/help, recovered answer space and mobile reachability. Document checks use synthetic raw PDF/TXT/Markdown/DOCX with offline providers and temporary databases: complete extraction/history, MIME/content mismatch, malformed/encrypted/empty/oversize, ZIP/XML/page/stream bounds, private parser diagnostics, owner isolation, ordered idempotency/quota races, preview/deletion and retained charges. Closing a shared preview must never submit its surrounding form. Verify live upload/preview/remove only with a disposable synthetic draft and no /turns requests; never regenerate existing readings or use a real model merely for layout.

Run pure conference regressions with `docker compose -f compose.dev.yaml exec frontend npm run test:deadlines`, or `npm run test:deadlines` inside frontend/. The build prebuild hook runs the same tests, including production image/Actions builds. Tests cover URL round trips, invalid parameters, exact-zone/PT daylight-saving behavior, edition eligibility, source-date axes and meeting ranges. Real-browser checks cover detail history and responsive interactions.
