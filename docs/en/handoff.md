# New contributor handoff

[中文](../zh-CN/handoff.md) | [English](../en/handoff.md)

Read this first, then start with [development](development.md). The product aims to acquire, recommend and analyze papers. The implemented baseline is the application foundation plus bounded source integration. Use [shared progress](progress.md) for current status.

## Understand the baseline

| Area | Available | Next work |
| --- | --- | --- |
| Application | Bilingual/themed web, administrator, search, saved papers, notes, citation export and date snapshot | Integrate real data and services |
| Sources | Two fixed arXiv/OSDI adapters, up to 12 records each per refresh | DATA-01: continuous ingestion, verification, screening and coverage |
| Recommendation | Topic filters, curated order and time order | REC-01: inputs/feedback, retrieval/ranking baseline and evaluation |
| Analysis | Four-question UI, curated examples and selected v1 excerpt evidence | ANA-01: real model, material parsing, evidence and quality evaluation |
| Engineering | Docker development/production configurations, shared AGENTS and basic tests | Preserve reproducibility and extend checks with each task |

Collection size changes with refreshes. Accept working UI separately from complete data/algorithm capabilities. See the [technical plan](technical-plan.md) for the breakdown and upstream references.

## First handoff steps

1. Clone with SHA-256-compatible Git and read the root `AGENTS.md`.
2. Read [progress](progress.md), [requirements](requirements.md) and [architecture](architecture.md). FR IDs describe requirements; DATA-01/REC-01/ANA-01 describe near-term shared work.
3. Create a private `.env.local` from `.env.example` and set your local administrator credentials.
4. Edit on the host and start dependencies with `docker compose -f compose.dev.yaml up --build`. The web is `127.0.0.1:5173`; OpenAPI is `127.0.0.1:8091/docs`.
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
| 6 | `feed/routes.py`, `search/routes.py` | Current basic ordering/keyword matching and future recommendation boundaries |
| 7 | `library`, `export` | Private records and citation output, including author/field completeness |
| 8 | `deadlines`, `topics` | Date precision/zones and topic/account-preference API |

Paths after the first row are relative to `backend/app/`. Chinese responsibility/constraint comments have been added. Keep them current when changing behavior, explaining inputs/outputs, limits and design reasons. `topics` exposes a preference API while frontend interests remain browser-local; define synchronization before connecting them.

## Frontend reading order

Read `frontend/src/App.tsx` for navigation/composition, then `shared/api.ts`, `shared/types.ts` and the relevant `features/*`. Features own pages, requests and CSS. `shared` contains stable controls, the logo, dialogs and the global scroll policy. See [design](design.md).

Agree with the backend on fields, material scope, nulls, job states and errors before implementation. Integrate against replayable examples. Keep static examples separate from real ranking or model-analysis results.

## Suggested two-person split

| Iteration | Service/data work | UI/integration work | Shared deliverable |
| --- | --- | --- | --- |
| DATA-01 | Continuous acquisition, verification, deduplication and job contract for one source | Source status, filters, missing fields and failures | Fixed fixtures, counts, errors and incremental acceptance |
| REC-01 | Inputs, candidates, baseline, feedback and offline evaluation | Interests, recommendation reasons and read/feedback controls | Same candidates and independent relevance examples |
| ANA-01 | Material structure, provider adapter, evidence validation and cached jobs | Questions/conditions/evidence/status and reading presentation | Analysis schema, human-reviewed set and failure examples |

This is a suggested split; no person is assigned yet. Coordinate entry files, shared types and styles. Assign an owner and merge order for contract changes. Tonight's handoff can use main; subsequent features use `feat/...` branches and PRs.

## Suggested AI starting instruction

```text
Read AGENTS.md, docs/en/handoff.md, docs/progress.json
and docs/en/technical-plan.md,
then the target module's AGENTS.md and code.
Explain existing behavior, gaps, I/O and file ownership before editing.
Select one unassigned DATA-01/REC-01/ANA-01 task, propose its interface
and file scope, then use the default Docker workflow for implementation.
Do not mark UI examples, bounded imports or curated cards as a complete
recommendation/automatic-analysis system.
Preserve existing features; do not claim all tasks or check every box.
Update the progress source, regenerate both language views, run --check
and report only checks that actually ran.
```

## Leave a usable handoff

In the same progress source, record the milestone, contributors, task state, changes and verification. Leave clear inputs/outputs and next steps for unfinished work. Update both language documents in the same commit; avoid parallel final-version copies.

The live service currently runs with systemd/Uvicorn/Caddy. Docker images support team validation and delivery. The maintainer shares actual server addresses, SSH access, unrelated-project boundaries and release operations in a separate private local guide; the public repository does not contain that configuration.
