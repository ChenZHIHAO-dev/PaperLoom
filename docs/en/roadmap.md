# Roadmap and acceptance

[中文](../zh-CN/roadmap.md) | [English](../en/roadmap.md)

This page owns stages, sequencing and acceptance. Checkboxes, ownership, current status and milestone changes live in [progress](progress.md), generated from [progress.json](../progress.json). Update that same record for each handoff.

## Current baseline

The application foundation is runnable: responsive web, administrator login, discovery/search, metadata/original abstracts, curated reading examples, saved notes, citation export and selected conference dates. Persisted rolling schedules and unified computing/embodied directions drive paged arXiv, fixed OSDI/ICML catalogs, Crossref/AAAI and credentialed IEEE. A separate cached stage links publication bibliographies. Docker development and production builds/runtimes have also been checked.

The central data and intelligent-processing gaps remain: coverage evaluation, identity-conflict review, personalized recommendation and automatic paper analysis. The next stages address them; see the [technical plan](technical-plan.md) for subproblems.

## DATA-01: establish continuous, reliable paper data

The current bounded development scope is accepted on 300 papers across ten populated sources and fourteen topics: persistent provider cooldowns, local-first publication evidence, conservative cross-source canonical identities/old-ID aliases and read-only quality checks. All 90 preprints have check records; 54 are reliably linked and 36 await completion of provider queries. DBLP remains externally challenged. Population recall, additional editions and fuzzy-conflict review are extensions; missing abstracts remain explicit.

Related: FR-07, 09, 16, 17 and 36.

| Work | Deliverable | Acceptance |
| --- | --- | --- |
| Incremental acquisition | Selected sources with date semantics, pagination/checkpoints and update rules | Multiple batches resume; failures retain existing records |
| Fields and linking | IDs, versions, titles, abstracts, authors, venues and field provenance | Duplicates/older versions preserve newer data; conflicts have a state |
| Screening | Explainable scope, date and material-quality rules | Record fetched/imported/filtered counts and reasons, with replay fixtures |
| Source status | Jobs, provider diagnostics/cooldowns, latest outcomes, limits and actual channels | Browsing does not query upstream; failures can be located |

Quality acceptance also checks canonical identities, old links, private-data preservation, every page and explicit material gaps. The 44 labelled identity pairs are a bounded regression set, not a population precision/recall estimate.

Extend an existing adapter and create replayable examples before widening conference, journal or preprint coverage. Check each source's terms and field reliability.

## REC-01: recommendation baseline and evaluation

Related: FR-02 through FR-06. Once data work supplies stable candidates, build a reproducible comparison and usable recommendation flow.

| Work | Deliverable | Acceptance |
| --- | --- | --- |
| Inputs and feedback | Interests/keywords, read/seen history and reversible feedback | Users express what they want, reduce repeats and can revisit papers |
| Rule baseline | Keywords, topics, time and deduplication | Same input reproduces; reasons match actual factors |
| Small-model comparison | Optional embedding retrieval and reranking | Report Recall@K/nDCG@K, latency and cost on the same independent examples |
| Runtime fallback | Rules, small models and external services can be enabled separately | Browsing, search and export work when compute services are unavailable |

Use dwell time as an auxiliary signal. Store relevance, publication metadata and content evidence separately. Choose a default model after comparison.

## ANA-01: evidence-grounded paper analysis

Related: FR-10 through FR-12, 16, 31 and 34. Integrate one real model API first, generate four-question/condition cards from obtained material, and retain curated examples as a comparison.

| Work | Deliverable | Acceptance |
| --- | --- | --- |
| Provider adapter | Server configuration, timeout, model identity and structured output | One real API works; provider failure preserves the original abstract |
| Material and evidence | Abstract/excerpt/full-text scope, version and locators | Each fact/number points to material; unreported details remain unknown |
| Jobs and budget | Stable job IDs, reuse, cache, usage and limits | Repeated clicks do not regenerate; timeout/restart/quota states are defined |
| Analysis quality | A human-reviewed set covering methods, systems and experimental papers | Record structural errors, missing evidence, incorrect numbers and failure categories |

Begin with on-demand generation. Cache keys include paper version, material scope, language and model/strategy version. Expand batch processing after examples pass review.

## Suggested two-person collaboration

For the first iteration, one contributor can implement DATA-01 and backend contracts while another implements source status, filters and result presentation. Agree on interfaces before separate work. REC-01 and ANA-01 can use the same split between service/data implementation and frontend interaction/integration. Claim the owner, status and file scope in the progress source; no person is assigned in advance.

This handoff may be completed on main. Subsequent features default to `feat/...` branches and checked PRs. See [development](development.md) for commands.

## Later work selected by demand

| Direction | Requirements | Verify first |
| --- | --- | --- |
| Full text, figures, translation and Q&A | FR-08, 11–15 | Permitted text, page/section/figure mapping and evidence for translations/answers |
| Publication, affiliation and CCF enrichment | FR-07, 09, 17, 21, 22, 36 | Official fields, rate limits, version linking and conflicts |
| Conference following/ICS | FR-23–25 | Ongoing updates, zones and stable event UIDs |
| Zotero and cross-paper organization | FR-19, 27–30 | Actual file import, then authorized collections and sync conflicts |
| Multi-user operation and scale | FR-01, 18, 31–33 | Invitation/revocation, isolation, usage and complete backup/restore |
| PWA/mini-program | FR-13, 20, 36 | Stable mobile web, then cache, login and device behavior |
| Fine-tuning/local inference | FR-34, 35 | Stable failure cases, independent tests and base-model/prompt comparisons |

## Shared release checks

- Login, search, detail, saving, note refresh, export and logout.
- Source success, duplicates, failure and interruption retry without losing user records.
- Material scope, version and locators; unknown fields and unanalyzed states.
- Desktop/mobile, language/theme, keyboard focus and the scroll dock.
- Backend tests, frontend build, production image and the affected real flow.
- Both language documents, the single progress source and a milestone entry stay synchronized.

A course demonstration still needs a real model API, showing material acquisition, analysis, evidence checking and saving/export, plus failure fallback. Training/fine-tuning follows evaluation results. Slides, video and the submitted image must match the actual release.
