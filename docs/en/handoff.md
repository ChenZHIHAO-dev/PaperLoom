# New contributor handoff

[中文](../zh-CN/handoff.md) | [English](../en/handoff.md)

Read this first, then start with [development](development.md). The product aims to acquire, recommend and analyze papers. The implemented baseline is the application foundation plus bounded source integration. Use [shared progress](progress.md) for current status.

## Understand the baseline

| Area | Available | Next work |
| --- | --- | --- |
| Application | Bilingual/themed web, administrator, search, saved papers, notes, citation export and date snapshot | Integrate real data and services |
| Sources | Persisted topic schedules, paged native sources/fixed catalogs and publication bibliography links | 300-paper acceptance, provider resilience and conservative aliases; broader editions/population evaluation remain extensions |
| Recommendation | Any/all-topic and publication/citation/recognition metadata filters, curated order and time order | REC-01: inputs/feedback, retrieval/ranking baseline and evaluation |
| Analysis | Full-text-first single-call bilingual narrative, personal API/automation/allowance/tasks/token UI, owned cache and optional related text; legacy history retained | ANA-01: coherent reading and mechanism checks; new live-paper quality remains to be sampled |
| Engineering | Docker development/production configurations, shared AGENTS and basic tests | Preserve reproducibility and extend checks with each task |

Collection size changes with refreshes. Accept working UI separately from complete data/algorithm capabilities. See the [technical plan](technical-plan.md) for the breakdown and upstream references.

## First handoff steps

1. Clone with SHA-256-compatible Git and read the root `AGENTS.md`.
   Read [contributing](../../CONTRIBUTING.en.md) for review conventions and the [two-developer example](development.md#two-developer-example) for parallel work.
2. Read [progress](progress.md), [requirements](requirements.md) and [architecture](architecture.md). FR IDs describe requirements; DATA-01/REC-01/ANA-01 describe near-term shared work.
3. Create a private `.env.local` from `.env.example` and set local administrator credentials.
4. Edit on the host and start dependencies with `docker compose -f compose.dev.yaml up --build -d --wait`. The web is `127.0.0.1:5173`; OpenAPI is `127.0.0.1:8091/docs`.
5. Exercise browse/search → login → save → note → refresh → export → logout, then inspect source status and dates. Check the scope of abstracts and curated examples.
6. Read code in the order below. Choose a task and agree on contracts, files and acceptance before claiming it.
7. Record it in `docs/progress.json`; after implementation, run checks, regenerate both views and commit code plus docs.

Docker supplies repeatable dependencies. Edit the host Git worktree, not container files. Rebuild after dependency changes. See [development](development.md).

## Backend reading order

| Order | File | Focus |
| --- | --- | --- |
| 1 | `backend/app/main.py` | Lifespan, source executor, API composition, write-origin checks and static serving |
| 2 | `settings.py`, `db.py` | Environment/database configuration, tables, seed initialization and existing-record protection |
| 3 | `auth/dependencies.py`, `auth/routes.py`, `security.py` | Sessions, password hashing, permissions and logout |
| 4 | `papers/repository.py` | Metadata, user state, material scope and version-bound curated cards |
| 5 | `sources/routes.py` → `service.py` → `adapters.py` | Triggering, throttling/cache/upsert, parsing and failure retention |
| 6 | `feed/routes.py` → `feed/filters.py`, `search/routes.py` | Real metadata filters before paging, option coverage, literal search and future recommendation boundaries |
| 7 | `library`, `export` | Private records and citation output, including author/field completeness |
| 8 | `deadlines`, `topics` | Date precision/zones and topic/account-preference API |

Paths after the first row are relative to `backend/app/`. Chinese responsibility/constraint comments have been added. Keep them current when changing behavior, explaining inputs/outputs, limits and design reasons. `topics` exposes a preference API while frontend interests remain browser-local; define synchronization before connecting them.

## Frontend reading order

Read `frontend/src/App.tsx` for navigation/composition, then `shared/api.ts`, `shared/types.ts` and the relevant `features/*`. Features own pages, requests and CSS. `shared` contains stable controls, the logo, dialogs and the global scroll policy. See [design](design.md).

Agree with the backend on fields, material scope, nulls, job states and errors before implementation. Integrate against replayable examples. Keep static examples separate from real ranking or model-analysis results.

Task state is maintained in [progress](progress.md); branches, integration and commits are described in [development](development.md).

## Suggested AI starting instruction

```text
Read AGENTS.md, docs/en/handoff.md, docs/progress.json
and docs/en/technical-plan.md,
then the target module's AGENTS.md and code.
Explain existing behavior, gaps, I/O and file ownership before editing.
Select one unassigned work item from the progress source, propose its interface
and file scope, then use the default Docker workflow for implementation.
Do not mark UI examples, bounded imports or curated cards as a complete
recommendation/automatic-analysis system.
Preserve existing features; do not claim all tasks or check every box.
Update the progress source, regenerate both language views, run --check
and report only checks that actually ran.
```

## Leave a usable handoff

In the same progress source, record the milestone, contributors, task state, changes and verification. Leave clear inputs/outputs and next steps for unfinished work. Update both language documents in the same commit; avoid parallel final-version copies.

Production runs the app image through Docker Compose behind Caddy. Public GHCR is the normal release channel: Actions verifies/uploads images and the server anonymously pulls/upgrades; archives remain for offline delivery/recovery; the retired native deployment is archived and original paths are removed. The maintainer shares actual server addresses, SSH access, unrelated-project boundaries and release operations in a separate private local guide; the public repository does not contain that configuration.

## ANA-01 handoff

The current path is one whole-material API request for four connected Chinese/English explanations. `narrative.py` loads `policies/narrative.md` into the actual system message and performs basic JSON/nonempty checks. Known optional references resolve to frozen text; unknown references do not block prose. Complete body text takes priority, with complete-abstract fallback only for actual acquisition/parsing failure. Output is AI-generated rather than strictly fact-verified.

Read `control_settings.py` → `ownership.py` → `management.py`/`management_routes.py` → `materials.py` → `automatic.py` → `narrative.py`/policy → `provider.py`; inspect `usage.py` for accounting, then frontend `features/analysis` and `ReadingAnalysis.tsx`. Model profiles, allowances and switches come only from each owner's persistent database row; saving is hot and does not enable automation. New accounts need their own connection/key, and personal advanced settings own the output-parameter name and model proxy. Deployment environment settings cover administrator/database/deployment/source/conference needs. Existing model environment settings are upgraded only through explicit `config_migration`, never by normal startup; fresh installs configure the UI directly.

Keep personal automation off for controlled development. Generate/regenerate/cancel in My uses owner-bound ten-minute preview and idempotent confirmation. Preserve prior success during replacement, pending/cancelled owner state, call-free bilingual GETs and account isolation. Allowance/switch edits retain confirmed manual work; provider/material changes need fresh authorization. Count actual requests once, retain failed/uncertain charges and display unknown usage separately. Historical successes/failures are readable data, not a reason to restore retired execution tools or silently retry failures.

Use offline providers for mechanism regressions and record actual browser/API outcomes in the shared progress source. Code changes, a higher allowance or synthetic examples do not grant paid-trial authorization or establish broad prose quality. See [architecture](architecture.md#ana-01-background-analysis-and-public-reading) for storage/API contracts and [development](development.md#ana-01-model-configuration) for configuration, upgrades and single-paper checks.
