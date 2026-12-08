# Development progress and milestone history

[中文](../zh-CN/progress.md) | [English](../en/progress.md)

> Generated from [progress.json](../progress.json). Edit that source and run `python tools/render_progress.py`; do not edit this page directly.

Updated: 2026-12-09. Current milestone: `release-manager-2026-12-09`; runtime version: `0.1.0`.

The entries below are handoff milestones, not claims that matching Git tags exist. Check source references against Git history.

## Current implementation scope

- [x] **Application foundation and interaction** — Implemented. Responsive web, language/theme settings, global mobile navigation and the basic user flow are available.
- [x] **Administrator and personal records** — Implemented. Administrator login, saved papers, private notes and BibTeX/RIS work within the current scope; registration is closed.
- [ ] **Paper-source integration** — Partial. Persisted rolling schedules, fourteen unified directions, native paging/checkpoints/version guards, local-first publication verification, provider cooldowns and conservative canonical identity are implemented and accepted on a 300-paper development sample. Fixed editions, a live IEEE key, population coverage and fuzzy identity review remain limitations.
- [ ] **Personalized recommendation system** — Pending. The feed uses basic topic/time ordering; feedback, retrieval/reranking models and recommendation evaluation are not implemented.
- [ ] **Paper analysis** — Partial. The four-question UI and curated examples exist; parsing, evidence extraction, model calls and quality evaluation remain pending.
- [x] **Development and image foundation** — Implemented. Development containers, production Compose and data migration are verified; Actions publishes public GHCR with a short-lived token, with anonymous server pull/up and public flows checked.

## Next shared work items

See the [technical plan](technical-plan.md) for the breakdown and interfaces, and [handoff](handoff.md) for suggested ownership.

### DATA-01 · Continuous ingestion and verification

- [x] Implemented · Codex
- FR: FR-07, FR-09, FR-16, FR-17, FR-36
- Deliverable: Current 300-paper development scope: scheduled/manual increments, checkpoints, fourteen directions, persistent provider cooldowns, local-first publication checks, conservative canonical identity/aliases and quality tools. Population coverage, additional editions and fuzzy identity decisions are extensions.
- Acceptance: Accepted within the current 300-paper development scope: incremental/frozen-scope regressions, provider outcome partitions/persistent cooldowns, 44 identity cases, 28 actual merges with alias compatibility, ten populated sources/fourteen topics, integrity and private-table preservation. All 90 preprints have check records: 54 reliable links and 36 incomplete provider queries awaiting verification; this does not establish population coverage or every publication status.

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
| FR-02 | ☐ | Research interests | **Partial**: Fourteen concrete directions support filters, collection and device interests; legacy aggregate preferences expand compatibly, while account UI sync and natural-language profiles remain pending. |
| FR-03 | ☐ | Discovery and recommendation | **Partial**: The feed supports topic filters, curated order and date order; personalized recommendation remains unimplemented. |
| FR-04 | ☐ | Reading history and recommendation deduplication | **Pending**: Stable paper IDs deduplicate imports; per-user read/seen history and repeat suppression remain pending. |
| FR-05 | ☐ | Recommendation feedback | **Pending**: Reversible relevance/later feedback and its ranking effects remain pending. |
| FR-06 | ☑ | Basic search | **Implemented**: Local title/author/arXiv-ID/abstract/tag text search supports paging, title-only scope and hit excerpts; method-adoption relations, DOI and semantic retrieval remain pending. |
| FR-07 | ☑ | Metadata, abstract and source cards | **Implemented**: Available metadata, original abstracts and source links are shown; missing fields and incomplete author lists are marked. |
| FR-08 | ☐ | Source figures | **Pending**: Current covers are application illustrations; figure extraction, captions and page mapping remain pending. |
| FR-09 | ☐ | Affiliation and citation enrichment | **Partial**: Publication bibliography enrichment retains source, time and identity conflicts; affiliation and citation-count enrichment remain pending. |
| FR-10 | ☐ | Four-question reading cards | **Partial**: The reading UI and editorial examples exist; automatic LLM extraction and analysis remain pending. |
| FR-11 | ☐ | Experiment conditions | **Partial**: A selected PagedAttention excerpt card includes conditions and source locators; general extraction remains pending. |
| FR-12 | ☐ | Evidence locators | **Partial**: Source links and selected v1 PDF page locators work; general paragraph/figure anchors remain pending. |
| FR-13 | ☐ | Full-paper reader and progress | **Pending**: Full text opens externally; an integrated reader, return position and annotations remain pending. |
| FR-14 | ☐ | Paragraph translation and terminology | **Pending**: Bilingual UI and editorial examples exist; automatic paper translation and glossaries remain pending. |
| FR-15 | ☐ | Paper-grounded Q&A | **Pending**: Paper Q&A with material scope and evidence remains pending. |
| FR-16 | ☐ | Background jobs | **Partial**: Collection jobs have frozen scopes, checkpoints, persisted leased schedules, automatic/manual resume, classified counters and restart recovery; generation jobs, cancellation and usage accounting remain pending. |
| FR-17 | ☐ | Versions and publication links | **Partial**: Version protection, bibliography links, conservative cross-source canonical IDs and old-ID aliases preserve native evidence/private notes/versions. Conflicting or fuzzy identities require review; broad coverage is separate. |
| FR-18 | ☐ | Saved papers, notes and reading state | **Partial**: Saved papers, private notes and restart persistence work; reading progress, tags and lists remain pending. |
| FR-19 | ☐ | Citation and data export | **Partial**: BibTeX/RIS export works; Markdown/CSV/JSON export remains pending. |
| FR-20 | ☐ | Stable links and sharing | **Partial**: Stable-ID detail links work; sharing controls, version links and previews remain pending. |
| FR-21 | ☐ | CCF catalog | **Pending**: A versioned catalog with official sources and fields remains pending. |
| FR-22 | ☐ | Publication type verification | **Pending**: Some examples have venue labels; systematic main-track/workshop/paper-type verification remains pending. |
| FR-23 | ☑ | Selected conference dates and events | **Implemented**: The CCF 2026 directory covers 386 conference and 295 journal recommendations with AI A/B filters, 12-item pages, complete official ICML milestones and community annual dates. |
| FR-24 | ☐ | Time zones and expiry | **Partial**: Original timezones,UTC,AoE,precision,daily source checks,failure retention and conflict indicators are implemented; user-zone switching and full change history remain planned. |
| FR-25 | ☐ | Conference following and ICS | **Partial**: Conference events refresh daily; following and calendar download/subscription remain planned. |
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

### release-manager-2026-12-09 · Interactive production release maintenance

2026-12-09 · Implemented · Contributors:  · Source ref: `main`

- Added a host menu and CLI for verified pulls, one stopped-write SQLite snapshot, configuration rotation, container checks and targeted image cleanup. Rollback keeps the live database; same-version updates preserve backups, failed switches restore configuration and interrupted transactions support explicit recovery.
- All 25 maintenance tests passed in an isolated Linux directory, with independent safety review. Live status/menu, same-version no-op and backup quick_check passed. Installed the entry, reconciled manually changed release metadata and removed three old images, retaining current and previous versions without changing the app container, Caddy, other services or private settings.
- Paired deployment docs and private host guidance are updated. Database restore is separate, and images referenced by other containers or unverified shared identities remain protected.

### conference-directory-2026-12-09 · CCF venue directory, milestones and daily checks

2026-12-09 · Implemented · Contributors:  · Source ref: `771998957f74d30f32d4ee7395f32d60af4073a2bf7d32f55d0cc9eb4592db26`

- Imported 681 CCF 2026 seventh-edition recommendation rows cross-checked against the requested mirror and retained unranked MLSys; AI conferences include 7 A and 14 B venues, with classification and correction provenance.
- Added persistent daily date caching, community public data and cross-checked official ICML pages; preserved precision, source timezones, abstract eligibility, concurrency/restart recovery, last-good data and conflicts.
- Venue UI filters by conference/journal, field, rank, name and status with 12-item pages; full timelines, local publication-evidence paper associations and DBLP links are connected.
- All 425 backend regressions and two additional API tests passed, along with the production frontend build and live community/ICML refresh. Browser checks covered filters, pagination, full milestones and 390px layouts. Independent review found a Chinese date-note fallback issue, now fixed. Production container deployment is separate.

### ui-refresh-2026-12-08 · Frontend layout, theme and interaction refresh

2026-12-08 · Completed · Contributors:  · Source ref: `e7c1274bda3bd566ce0a8e2eceb75a3798ff76b662dbc9890e9b32f3b0609916`

- Added DESIGN.md and paired frontend design rules for white/neutral light, graphite dark, blue actions and natural Chinese spacing.
- Moved collection into a sectioned modal, aligned responsive cards, exposed existing server-side any-topic filtering, kept paper identity/close and section navigation visible, and added conference detail dialogs with actual dates and sources.
- Shared Coming soon feedback covers dedicated reading, intersections, year/venue, quality, CCF and journal-directory entries. Collection backend, personalized ranking and automatic date synchronization are unchanged.
- Production frontend build, Prettier, 58 catalog/search/account/topic/deadline API regressions, 210 relative documentation links and progress synchronization passed. Real-browser checks covered desktop/390px mobile, bilingual theme states, any-topic filters, modal close and keyboard focus. Independent UI review scored 8/10; panel wording, repeated help, preview weight and mobile excerpt length were revised. No production deployment.

### data01-round1-2026-12-06 · DATA-01: multi-source continuous collection and publication linkage

2026-12-06 · Completed · Contributors: Codex · Source ref: `ooo1`

- Added frozen scopes, page budgets, atomic checkpoints/counters, incremental watermarks and manual resume; fallback feeds do not complete primary queries.
- Added ICML/PMLR, AAAI/Crossref and IEEE metadata adapters with credential isolation; non-arXiv sources are bounded samples and live IEEE access remains unverified without a key.
- Added scope configuration, task status, classified counters and resume controls; the full DATA-01 work item remains in progress.
- 54 backend tests, the production frontend build and progress synchronization passed against isolated temporary databases.
- Real UI collection in isolated containers imported 12 ICML and 12 AAAI records; arXiv paused/resumed in batches of five to 10 records with consistent checkpoints/counters.
- Checked desktop/mobile, Chinese/English, light/dark and administrator controls after logout; mobile had no horizontal overflow. Live IEEE access awaits a key; existing services were not deployed.
- Integrated verified files into the original mounted Docker development tree. Hot reload exposes five source entries; 55 backend tests and the frontend build passed. Legacy jobs retain missing classified counts rather than inventing zeros. Consistent backup and per-table digests verified preservation of accounts, sessions, saved notes and papers; the existing Dockerfile/private configuration were retained. This is development-environment integration.
- Added embodied parent/eight child upstream presets, multi-topic filters and publication-evidence states without rewriting stored bibliographies/notes; cross-source acceptance verification remains pending.
- Embodied-topic and publication-evidence changes passed 81 backend tests and the production frontend build; a bounded official arXiv query returned 10 candidates, with 8 passing VLA rules, integrated into the original hot-reload tree.
- Ran one embodied-preset collection with a 12-record run budget in the development database: 10 new and 2 unchanged, paused at its budget; account/session/saved-note digests matched and all original paper IDs remained.
- Verified 22 embodied records, 6 VLA records and the publication-state explanation in the live UI. Checked desktop/mobile and Chinese/English light/dark displays with no browser error logs, then restored display settings.
- Implemented persisted rolling schedules and native multi-source mappings for six computing directions plus embodied topics: partitioned arXiv queries, Crossref/AAAI update cursors, complete ICML/OSDI catalog snapshots and IEEE insertion-date/offset queries.
- Added separate publication bibliography backfill with Crossref/DBLP identity checks, registered PMLR catalog fallback and candidate conflicts; acquisition, preprint dates and private records remain separate from venue/year/DOI/evidence display.
- 149 offline backend tests and the production frontend build passed. A live default-scope probe fetched 3 candidates from each of 5 sources: 15 fetched, 8 imported and 7 filtered, without failures/degradation, in a temporary database rather than a coverage claim.
- Live probes linked PagedAttention to SOSP2023/DOI and Speculative Decoding to official PMLR ICML2023. DBLP returned an HTML challenge rather than JSON; failures are retained and permitted registered-source fallbacks are used.
- An isolated administrator UI verified save/load, run-now while disabled, bilingual/light/dark states, mobile without horizontal overflow and hidden administrator controls after logout.
- Integrated into the original mounted development tree and enabled a 360-minute rolling schedule; the first automatic job was observed dispatching with increasing page counters. The first existing-paper batch checked 25 and linked 6, with further queue processing continuing. Backup/table digests confirmed preservation of accounts, sessions, saved notes and preferences and all original paper IDs; live UI checks verified the SOSP2023 DOI and official ICML2023 evidence.
- Unified fourteen concrete directions and one platform-neutral collection form, removed the category-code field and aggregate-topic entry, kept draft source selection editable during active work and made header refresh honor the saved scope. Publication labels use explicit conference/journal types with legacy cache/preference/frozen-job compatibility.
- The unified-scope/publication-kind changes passed178 backend regressions and the production frontend build. A disposable slow-import UI verified arXiv/OSDI deselection during work, Crossref-only saving and empty-source validation; no aggregate topic remained in Discover/interests, conference/journal labels were correct, and bilingual/light/dark/mobile/logout checks passed.
- Integrated the unified configuration into the original mounted development tree. Live UI showed fourteen concrete topics, conference labels for ICML and journal labels for Nature/JMLR with no browser errors. The legacy selection expanded compatibly and the original360-minute schedule was restored; consistent-backup digests confirmed accounts, sessions, saved notes/preferences and all774 existing paper IDs were retained.
- Added Discover/search paging, full filtered totals and page jumps. Search exposes actual matched fields/excerpts and title-only scope while preserving literal keyword semantics rather than inferring method adoption. Added bounded public-material classification caching with private-state isolation.
- Paging and search evidence passed 201 offline backend tests and the production frontend build. A disposable 139-record UI verified Discover/search navigation, last pages, jump validation, filter resets and page retention after saving; title-only versus abstract hits, verbatim highlights, bilingual/light/dark states, mobile without horizontal overflow and hidden administrator controls after logout passed with no browser error logs.
- Integrated paging and match evidence into the original Docker-mounted tree. The live 8,147-record catalog reached page two; FlashAttention returned 48 metadata matches versus four title-only hits, with actual abstract excerpts for TensorLean and the Softmax paper. Reused topic classification reduced consecutive page requests to about one second from about four. Account/session/saved-note/preference table digests matched, all 8,145 pre-change paper IDs remained, and the enabled 360-minute schedule was restored with collection continuing.
- Added official CVPR2025/CoRL2025 catalogs and public accepted OpenReview topic search for ICLR2025/NeurIPS2025/TMLR with shared directions, paging budgets/checkpoints and truthful dates. Missing catalog abstracts stay missing; OpenReview ordering is not trusted and raw account fields are not cached. Added an independent immediate schedule toggle preserving saved scope, drafts, active work and private data. Only bookmark removal exists; global catalog deletion remains unimplemented.
- This iteration passed 266 offline backend regressions; 34 affected checks passed again after the acceptance-date clarification, and the production frontend build passed. An isolated live probe fetched three candidates from each new source: 15 fetched, seven new, eight filtered and no failures, without claiming broad coverage. A disposable UI verified five-source selection, conference/journal labels, immediate toggling with an active lease, retained empty-source/invalid-interval drafts, save validation, bilingual/light/dark/mobile layouts without horizontal overflow, hidden administrator controls after logout and no browser error logs.
- Integrated into the original Docker hot-reload tree with eleven registered source entries. The five additions joined the existing saved scope while fourteen directions and the enabled 360-minute interval remained. The first automatic run acquired 44 CoRL records; the live π0.5 result displayed Conference: CoRL2025, with other sources queued in sequence. All 8,151 pre-change paper IDs remained, account/session/saved-note/preference table digests matched, and guest UI showed the sources without administrator toggles or browser errors.
- Backed up and reduced the authorized 8,376-paper development catalog to 300 across fourteen directions/current sources, with scheduling off and old scopes archived. Added persisted provider cooldowns/outcome partitions/local-first evidence, canonical identities and alias-compatible detail/library/export, private recovery archives, robotics-context precision guards and frozen-rule revision migration; conflicts remain unmerged.
- This iteration passed 361 backend tests, the production frontend build and 44/44 public-bibliography identity cases. The real 300-paper clone merged 28 duplicate records, retained six conflicting identifier pairs and refilled 28 from recovery. Quality checks found healthy SQLite integrity, zero foreign-key errors, no remaining strong-evidence duplicates, 28 valid aliases, ten populated sources and all fourteen topics.
- Real verification checked all 90 preprints: 54 reliable links (28 local formal-bibliography matches in this run) and 36 incomplete latest queries, including five retained review candidates. Crossref/PMLR were available; DBLP returned an access challenge and is persistently paused. No access controls were bypassed and failures were not labelled unpublished. The 81 records without abstracts retain explicit material scope.
- An isolated UI checked Chinese/English, light/dark, 390px mobile without horizontal overflow, administrator provider diagnostics and controls hidden after logout. Integrated into the original Docker hot-reload tree: exactly 300 papers, six distinct 50-paper pages, one PruneNAS result with arXiv/Crossref native IDs and formal evidence, and working old-ID detail. Accounts/sessions/library/preferences matched the full 8,376-paper recovery backup table-for-table. Scheduling remains off and old collection jobs are archived. The current 300-paper DATA-01 development scope is accepted; broad coverage and fuzzy-conflict review remain extensions.
- Added an independent persisted publication-verification switch and a configurable 1–365-day unresolved retry interval, default seven, decoupled from collection. Toggles bypass draft validation; interval saves only reschedule pending checks. Migration remains disabled, evidence/provider cooldowns are retained and queued automatic callbacks recheck the switch before starting. All 387 backend regressions and the production frontend build passed.
- An isolated real UI verified enabling publication checks while collection remained off, disabling despite retained zero-day/empty-source drafts, saving fourteen days across reload without changing either switch, then restoring seven. Chinese/English, light/dark, 390px mobile without horizontal overflow and hidden controls after logout passed with no browser errors; the UI service used synthetic data and disabled upstream calls.
- Integrated into the original Docker hot-reload tree: 300 papers, all 90 verification evidence records and 54 reliable links retained; 36 pending deadlines moved to seven days after their last checks. Papers, accounts/sessions/library/preferences, collection schedule/jobs, source counts, identity aliases/native bibliographies and provider cooldowns matched the consistent pre-migration backup table-for-table. Collection and automatic publication verification both remain disabled.
- 2026-12-07 PR review fixes: require compatible author names/initials and reject explicit conflicts; validate backup content for deleted bibliographic/dependent rows under a write lock, encode file URIs and close snapshot connections. Added 14 regressions; 401 backend tests and production frontend build passed. No production deployment.

### image-retention-2026-12-05 · Production image retention

2026-12-05 · Completed · Contributors: maintainer · Source ref: `0875554`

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
