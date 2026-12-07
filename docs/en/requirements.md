# Product requirements

[中文](../zh-CN/requirements.md) | [English](../en/requirements.md)

PaperLoom supports computer-science paper discovery and reading. Its main flow is **discover/search → source checking and reading → save/notes → citation export**. Mobile emphasizes screening; desktop emphasizes methods, evidence and experiment conditions.

This table defines FR-01 through FR-36 and their acceptance scope. Current implementation status is maintained in [progress](progress.md), generated from [progress.json](../progress.json).

## Current scope and core gaps

The application foundation, administrator/personal records and curated reading examples are usable. Source integration supports persisted rolling schedules, unified computing/embodied directions, platform paging/checkpoints, fixed OSDI/ICML catalog snapshots and Crossref/DBLP publication bibliography links. Conservative cross-source identity merging, provider cooldowns and bounded development acceptance are implemented. Broad population coverage, fuzzy identity resolution, personalized recommendation and automatic analysis remain extensions.

The two principal technical workstreams are recommendation and paper analysis, both depending on reliable sources. See the [technical plan](technical-plan.md) for subproblems, interfaces and comparisons; near-term work uses DATA-01, REC-01 and ANA-01.

| ID | Capability | Acceptance target |
| --- | --- | --- |
| FR-01 | Accounts and sessions | Verify sessions, logout, revocation and private-data isolation for single-user and invited accounts. |
| FR-02 | Research interests | Save interests, keywords or seed papers and show how those inputs affect retrieval. |
| FR-03 | Discovery and recommendation | Produce reproducible candidates/ranking, show actual recommendation reasons and evaluate on independent examples. |
| FR-04 | Reading history and recommendation deduplication | Retain read/seen history, reduce repeated recommendations and allow deliberate revisits. |
| FR-05 | Recommendation feedback | Make feedback reversible and distinguish relevance, reading purpose and difficulty. |
| FR-06 | Basic search | Search titles, authors, identifiers and keywords with useful filters and clear empty states. |
| FR-07 | Metadata, abstract and source cards | Show available metadata and original abstracts with field provenance and missing states. |
| FR-08 | Source figures | Obtain permitted source figures with captions, paper versions and PDF/HTML locators. |
| FR-09 | Affiliation and citation enrichment | Track source and acquisition time for affiliations, counts and publication fields; review conflicts. |
| FR-10 | Four-question reading cards | Structure problem, problem evidence, method and validation into cards bound to input material and version. |
| FR-11 | Experiment conditions | Extract model, data, hardware, interconnect, workload and metrics, retaining not-reported states. |
| FR-12 | Evidence locators | Locate facts and reported numbers in the same-version abstract, paragraphs, figures, tables or pages. |
| FR-13 | Full-paper reader and progress | Provide desktop/mobile full-text reading with version-aware position and annotation recovery. |
| FR-14 | Paragraph translation and terminology | Preserve method names/formulas and map translations to original paragraphs, terminology and model versions. |
| FR-15 | Paper-grounded Q&A | Answer within the obtained paper material and provide evidence or an insufficient-material state. |
| FR-16 | Background jobs | Provide stable job IDs, status, retry/cancel and idempotency rules, with auditable generation usage. |
| FR-17 | Versions and publication links | Link paper versions and publication records while preserving old material, user records and conflict review. |
| FR-18 | Saved papers, notes and reading state | Persist saved papers, notes, tags and reading state per user across restarts and devices. |
| FR-19 | Citation and data export | Export citations from verified fields and provide BibTeX/RIS or structured records as needed. |
| FR-20 | Stable links and sharing | Share stable paper/version links without private records. |
| FR-21 | CCF catalog | Keep official source, field, category, catalog version and update time for CCF records. |
| FR-22 | Publication type verification | Distinguish main-track/workshop and paper types with verification evidence. |
| FR-23 | Selected conference dates and events | Maintain conference, abstract/full/notification and track events separately, with explicit unknown dates. |
| FR-24 | Time zones and expiry | Preserve original zones, precision and history; handle AoE, expiry and user display zones. |
| FR-25 | Conference following and ICS | Support conference following and distinct ICS download/subscription workflows with stable event UIDs. |
| FR-26 | Notes and research questions | Record reading insights, research questions and experiment plans; add daily goals when useful. |
| FR-27 | Manual Zotero connection | Import BibTeX/RIS into an actual Zotero version and verify fields. |
| FR-28 | Authorized Zotero sync | Incrementally sync authorized collections with duplicate, conflict and revocation handling. |
| FR-29 | Zotero reading plugin | Process user-selected paper material in a plugin while retaining native reading when the service is unavailable. |
| FR-30 | Cross-paper comparison | Compare methods and conditions with source links for each cell. |
| FR-31 | Source, model and budget settings | Configure connections, model/strategy versions and budgets while keeping secrets server-side. |
| FR-32 | Health and job status | Distinguish service health, source outcomes, jobs, queueing, usage and cost. |
| FR-33 | Recovery and storage management | Restore from consistent backups with explicit deletion scope, retention and storage limits. |
| FR-34 | Model service integration | Integrate external APIs or local/remote models through capability interfaces and retain existing results on failure. |
| FR-35 | Optional fine-tuning | Use stable failure cases and independent tests to compare base models, prompts and fine-tuning before training decisions. |
| FR-36 | Adapters and extensions | Extend sources, models, parsers and reading strategies through explicit contracts and versioned examples. |

## Content and interaction rules

1. Preserve canonical original titles, method names and technical terms; localized explanations support comprehension.
2. Distinguish metadata, abstracts, excerpts and full text; bind claims/numbers to obtained material and retain unknown fields.
3. Separate paper figures from application covers and export only available citation fields.
4. Isolate private records per account and retain browsing when sources/models fail.
5. Keep UI and data/model implementation separate; update status through the shared progress source.
