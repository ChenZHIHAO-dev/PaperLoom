# Development progress and milestone history

[中文](../zh-CN/progress.md) | [English](../en/progress.md)

> Generated from [progress.json](../progress.json). Edit that source and run `python tools/render_progress.py`; do not edit this page directly.

Updated: 2026-12-05. Current milestone: `image-retention-2026-12-05`; runtime version: `0.1.0`.

The entries below are handoff milestones, not claims that matching Git tags exist. Check source references against Git history.

## Current implementation scope

- [x] **Application foundation and interaction** — Implemented. Responsive web, language/theme settings, global mobile navigation and the basic user flow are available.
- [x] **Administrator and personal records** — Implemented. Administrator login, saved papers, private notes and BibTeX/RIS work within the current scope; registration is closed.
- [ ] **Paper-source integration** — Partial. Only two official adapters, up to 12 records each per refresh; continuous ingestion, wider coverage, linking and quality filtering remain core work.
- [ ] **Personalized recommendation system** — Pending. The feed uses basic topic/time ordering; feedback, retrieval/reranking models and recommendation evaluation are not implemented.
- [ ] **Paper analysis** — Partial. The four-question UI and curated examples exist; parsing, evidence extraction, model calls and quality evaluation remain pending.
- [x] **Development and image foundation** — Implemented. Development containers, production Compose and data migration are verified; Actions publishes public GHCR with a short-lived token, with anonymous server pull/up and public flows checked.

## Next shared work items

See the [technical plan](technical-plan.md) for the breakdown and interfaces, and [handoff](handoff.md) for suggested ownership.

### DATA-01 · Continuous ingestion and verification

- [ ] Pending · Unassigned
- FR: FR-07, FR-09, FR-16, FR-17, FR-36
- Deliverable: Extend one source with date windows, pagination/checkpoints and incremental updates; retain IDs, versions and field provenance, with replayable parser fixtures and filtering rules.
- Acceptance: Multiple batches resume; duplicates/older versions do not overwrite newer data; failures preserve records; report fetched/imported/filtered counts.

### REC-01 · Recommendation baseline and evaluation

- [ ] Pending · Unassigned
- FR: FR-02, FR-03, FR-04, FR-05, FR-06
- Deliverable: Create independent interest–paper examples; first build an explainable keyword/topic/time/dedup baseline, then compare embeddings and rerankers.
- Acceptance: Runs reproduce on the same candidates; report Recall@K/nDCG@K, latency and cost; UI reasons match actual ranking factors.

### ANA-01 · Evidence-grounded paper analysis

- [ ] Pending · Unassigned
- FR: FR-10, FR-11, FR-12, FR-16, FR-31, FR-34
- Deliverable: Integrate one model API with explicit material scope/version; return four-question/condition fields with locators, validate structure and cache job results.
- Acceptance: Human-reviewed examples check numbers and evidence; absent abstract details stay unknown; timeout/quota/provider failures preserve original reading.

### OPS-01 · Production-server container migration

- [x] Implemented · maintainer
- FR: FR-33, FR-36
- Deliverable: Server Docker/Compose installed; production app runs with a dedicated volume/private configuration, native fallback and public/data verification.
- Acceptance: Validate a backup on a separate port before stopping writes; retain the original service for rollback and check HTTPS, accounts, saved notes, source records and existing projects.

### OPS-02 · Image registry and release automation

- [x] Implemented · maintainer
- FR: FR-33, FR-36
- Deliverable: Read-only PR verification; main builds/verifies the same image before public GHCR publication; anonymous server pull/up with full commit tags/digests and offline archive fallback.
- Acceptance: PR/main Actions succeeded; public package and credential-free pull verified; running digest matches publication, with public login/export and production data preservation checked.

## Requirement status

[Requirements](requirements.md) defines the targets; this section owns the current status. A check applies only to the stated scope, not a project-wide percentage.

| ID | Done | Capability | Status and current scope |
| --- | --- | --- | --- |
| FR-01 | ☐ | Accounts and sessions | **Partial**: Administrator login, logout and record isolation work; invitations and registration remain pending. |
| FR-02 | ☐ | Research interests | **Partial**: Preset topics and browser interests work; natural-language interests, seed papers and account sync remain pending. |
| FR-03 | ☐ | Discovery and recommendation | **Partial**: The feed supports topic filters, curated order and date order; personalized recommendation remains unimplemented. |
| FR-04 | ☐ | Reading history and recommendation deduplication | **Pending**: Stable paper IDs deduplicate imports; per-user read/seen history and repeat suppression remain pending. |
| FR-05 | ☐ | Recommendation feedback | **Pending**: Reversible relevance/later feedback and its ranking effects remain pending. |
| FR-06 | ☑ | Basic search | **Implemented**: The local collection supports title, author, arXiv ID, abstract/tag keywords and topic filters; DOI and advanced filters are later extensions. |
| FR-07 | ☑ | Metadata, abstract and source cards | **Implemented**: Available metadata, original abstracts and source links are shown; missing fields and incomplete author lists are marked. |
| FR-08 | ☐ | Source figures | **Pending**: Current covers are application illustrations; figure extraction, captions and page mapping remain pending. |
| FR-09 | ☐ | Affiliation and citation enrichment | **Pending**: Affiliations, citation counts and field provenance/conflict handling remain pending. |
| FR-10 | ☐ | Four-question reading cards | **Partial**: The reading UI and editorial examples exist; automatic LLM extraction and analysis remain pending. |
| FR-11 | ☐ | Experiment conditions | **Partial**: A selected PagedAttention excerpt card includes conditions and source locators; general extraction remains pending. |
| FR-12 | ☐ | Evidence locators | **Partial**: Source links and selected v1 PDF page locators work; general paragraph/figure anchors remain pending. |
| FR-13 | ☐ | Full-paper reader and progress | **Pending**: Full text opens externally; an integrated reader, return position and annotations remain pending. |
| FR-14 | ☐ | Paragraph translation and terminology | **Pending**: Bilingual UI and editorial examples exist; automatic paper translation and glossaries remain pending. |
| FR-15 | ☐ | Paper-grounded Q&A | **Pending**: Paper Q&A with material scope and evidence remains pending. |
| FR-16 | ☐ | Background jobs | **Partial**: Source jobs have IDs, status, reuse and restart interruption handling; generation jobs, cancellation and usage accounting remain pending. |
| FR-17 | ☐ | Versions and publication links | **Partial**: Source versions, downgrade protection and card-version checks exist; version archives and publication linking remain pending. |
| FR-18 | ☐ | Saved papers, notes and reading state | **Partial**: Saved papers, private notes and restart persistence work; reading progress, tags and lists remain pending. |
| FR-19 | ☐ | Citation and data export | **Partial**: BibTeX/RIS export works; Markdown/CSV/JSON export remains pending. |
| FR-20 | ☐ | Stable links and sharing | **Partial**: Stable-ID detail links work; sharing controls, version links and previews remain pending. |
| FR-21 | ☐ | CCF catalog | **Pending**: A versioned catalog with official sources and fields remains pending. |
| FR-22 | ☐ | Publication type verification | **Pending**: Some examples have venue labels; systematic main-track/workshop/paper-type verification remains pending. |
| FR-23 | ☑ | Selected conference dates and events | **Implemented**: Eight directory entries include six venues with 21 sourced date events; unknown dates are marked and the snapshot is maintained manually. |
| FR-24 | ☐ | Time zones and expiry | **Partial**: Original zones, UTC, AoE and date precision are handled; user-zone switching and change history remain pending. |
| FR-25 | ☐ | Conference following and ICS | **Pending**: Following, calendar download/subscription and event updates remain pending. |
| FR-26 | ☐ | Notes and research questions | **Partial**: Free-form notes work; structured questions, experiment plans and daily goals remain pending. |
| FR-27 | ☐ | Manual Zotero connection | **Partial**: BibTeX/RIS downloads are available; actual Zotero import compatibility still needs a verified example. |
| FR-28 | ☐ | Authorized Zotero sync | **Pending**: Collection authorization, incremental sync, conflict handling and revocation remain pending. |
| FR-29 | ☐ | Zotero reading plugin | **Pending**: Selected-text processing, translation and evidence-note insertion remain pending. |
| FR-30 | ☐ | Cross-paper comparison | **Pending**: Condition/method comparison with per-cell provenance remains pending. |
| FR-31 | ☐ | Source, model and budget settings | **Partial**: Environment settings and fixed sources exist; model providers, strategy versions, budgets and management UI remain pending. |
| FR-32 | ☐ | Health and job status | **Partial**: Health, source outcomes, job status and errors are available; generation cost and full monitoring remain pending. |
| FR-33 | ☐ | Recovery and storage management | **Partial**: SQLite persistence, restart and backup steps exist; full restore drills, deletion and limits need acceptance checks. |
| FR-34 | ☐ | Model service integration | **Pending**: No live generation API is integrated; implement one provider and a failure fallback. |
| FR-35 | ☐ | Optional fine-tuning | **Pending**: Collect failure cases and an independent test set before comparing prompts, base models and fine-tuning. |
| FR-36 | ☐ | Adapters and extensions | **Partial**: Fixed-source adapters and curated-card entry points exist; general model/parser/strategy contracts remain pending. |

## Milestone and handoff history

### image-retention-2026-12-05 · Production image retention

2026-12-05 · Completed · Contributors: maintainer · Source ref: `main`

- Added preview-first retention with running/current/rollback/release consistency checks, retaining current and previous stable images without force/global prune.
- Passed 11 maintenance tests covering V3/V2 retention, V1 removal decisions, other-container/tag protection, state-change rejection and idempotence; added read-only Maintenance checks workflow.
- Server preview/application recorded the existing two versions with no deletion candidates; metadata stays in release.json, with containers and volumes unchanged.

### collaboration-guide-2026-12-05 · Contributor entry points and runtime guidance

2026-12-05 · Completed · Contributors: maintainer · Source ref: `ae6eb0d72fc5d7e9c2c28a5cb988b26258adfb72c70a54c1e84b1d7ae79550c4`

- Added live main workflow status, environment versions, preview navigation, source tree and collaboration overview; introduced paired contribution guides.
- Added parallel-work, peer-review and synchronization examples; distinguished Approve, Merge, image publication and website deployment.
- Verified one running server container, two images and one production volume; documented Docker storage, sudo access and database-only backups, and stored snapshots as standalone files.

### docker-production-2026-12-05 · Unified Docker development and production workflow

2026-12-05 · Completed · Contributors: maintainer · Source ref: `c623a98b1f2d7c9cda7561751470b4eae2c77b80691584d76de543af5a2757a6`

- Kept README for local usage/index; paired docs own development/releases, with no allocation document.
- Installed server Docker 29.1.3 and Compose 2.40.3; loaded the verified archive, validated on 18091 and cut over to original 8091.
- Migrated 38 papers, 24 source records and existing accounts/sessions to the production volume; table checks, restart persistence, public login/export and browser search passed.
- Production uses UID10001 and limits of 512 MiB/1 CPU/128 PIDs; Caddy/other services remain running, with the old unit stopped/disabled for fallback.
- After PR #2 merged, Actions passed 21 backend tests and same-image production checks, then published public GHCR. Credential-free server pull/up, tag/digest, data and public login/export were verified.
- Archived 2,278 native deployment entries with a full source comparison, then removed original paths; server root contains only README, docker and root-only legacy.

### handoff-2026-12-02 · Bilingual handoff and technical work breakdown

2026-12-03 · Completed · Contributors: maintainer · Source ref: `8fbf81c53be1290fcaeb32b8e7986c693430409ee78f95de17c2e5de013e7215`

- Organized paired usage, development, deployment and newcomer guides; host editing with Docker Compose is the team default, with branches and PRs for future features.
- Centralized 36 requirement states, DATA-01/REC-01/ANA-01 work items and milestones here; both progress views are generated.
- Added a source-backed recommendation and paper-analysis plan; continuous acquisition, personalized ranking and automatic analysis remain pending.
- Added Chinese responsibility/constraint comments to 29 backend Python files with identical ASTs after docstring removal; 21 backend tests passed.
- Updated the logo to a complete paper silhouette with a neural AI mark; frontend build, non-root container health and desktop/mobile checks passed.
- Relative file links across 50 public Markdown/AGENTS documents and progress synchronization passed; the actual server handbook remains in ignored local storage.

### ui-docker-docs · UI, shared conventions and Docker development

2026-12-02 · Completed · Contributors: maintainer · Source ref: `a5b8c2c`

- Refined the blue/violet theme, mobile scroll dock and sorting control while retaining reading behavior.
- Shared 24 AGENTS files, product/architecture/roadmap/design docs and real screenshots.
- Added development containers and production-image workflow; checked 21 container tests, proxy/reload and demo-image save/load.

### imported-title-label · Imported title-label correction

2026-12-02 · Completed · Contributors: maintainer · Source ref: `d203ac3`

- Cover accessible names fall back to the original title when no localized title is available.

### demo-foundation · First runnable demo

2026-12-02 · Completed · Contributors: maintainer · Source ref: `6804c77`

- Feature modules, administrator sessions, discovery/search/detail, saved notes and citation export.
- Added deployment files and usage documentation.

## Update convention

1. Claim a work item, set its status and file ownership, and coordinate before editing.
2. Record outcomes/checks and add a milestone for each handoff/release. Before adding the next entry, pin the previous `main` reference to its published commit; only the current entry may follow `main`.
3. Generate both views and run `python tools/render_progress.py --check`; commit code, both language documents and progress together.
