# Roadmap and acceptance

[中文](../zh-CN/roadmap.md) | [English](../en/roadmap.md)

This page owns stages, sequencing and acceptance. Checkboxes, ownership, current status and milestone changes live in [progress](progress.md), generated from [progress.json](../progress.json). Update that same record for each handoff.

## Current baseline

The application foundation is runnable: responsive web, administrator login, discovery/search, metadata/original abstracts, curated reading examples, saved notes, citation export and selected conference dates. Persisted rolling schedules and unified computing/embodied directions drive paged arXiv, fixed OSDI/ICML catalogs, Crossref/AAAI and credentialed IEEE. A separate cached stage links publication bibliographies. Docker development and production builds/runtimes have also been checked.

The remaining data/intelligent-processing gaps include coverage evaluation, identity-conflict review, personalized recommendation and broader real-paper quality evaluation. Advanced metadata filters and personal analysis operations now provide usable mechanisms. The next stages address them; see the [technical plan](technical-plan.md) for subproblems.

## DATA-01: establish continuous, reliable paper data

The earlier bounded development acceptance used 300 papers across ten populated sources and fourteen topics: persistent provider cooldowns, local-first publication evidence, conservative cross-source canonical identities/old-ID aliases and read-only quality checks. In that sample all 90 preprints had check records; 54 were reliably linked and 36 awaited completion of provider queries, with DBLP externally challenged. These are historical sample results; current counts belong in [progress](progress.md). Population recall, additional editions and fuzzy-conflict review are extensions; missing abstracts remain explicit.

Related: FR-07, 09, 16, 17 and 36.

| Work | Deliverable | Acceptance |
| --- | --- | --- |
| Incremental acquisition | Shared raw-candidate allowance, fair page turns, source date semantics and checkpoints | Batches resume with legacy scopes intact; failures retain existing records |
| Fields and linking | IDs, versions, titles, abstracts, authors, venues and field provenance | Duplicates/older versions preserve newer data; conflicts have a state |
| Screening | Explainable scope, date and material-quality rules | Record fetched/imported/filtered counts and reasons, with replay fixtures |
| Source status | Jobs, provider diagnostics/cooldowns, latest outcomes, limits and actual channels | Browsing does not query upstream; failures can be located |

Quality acceptance also checks canonical identities, old links, private-data preservation, every page and explicit material gaps. The 44 labelled identity pairs are a bounded regression set, not a population precision/recall estimate.

Extend an existing adapter and create replayable examples before widening conference, journal or preprint coverage. Check each source's terms and field reliability.

## REC-01: recommendation baseline and evaluation

Related: FR-02 through FR-06. This remains planned work. Existing collection, canonical identities, advanced filters, saves/notes and catalog/latest ordering are the foundation. Web interests are still device-local even though the topic-only account API exists; neither that filter nor the `recommended` API name is a personalized ranking model. The detailed contracts are in [the technical plan](technical-plan.md#rec-01-incremental-recommendation).

| Round | Deliverable | Acceptance |
| --- | --- | --- |
| 1 · Local recommendation baseline | Connect one account profile for directions/include/exclude terms; add versioned topic/lexical ranking and real reasons; retain catalog/latest comparisons | Account isolation and profile conflicts; same frozen inputs reproduce; filters and canonical deduplication precede stable pagination; honest cold start/empty results; no model/source calls on feed reads |
| 2 · Feedback and evaluation | Actual displayed-card exposures, separate open/read states and reversible relevant/irrelevant/later feedback, preserving saves/notes | Idempotency, undo/revisit and small-pool recovery; at least three directions × twenty planned judgments with held-out query/profile groups; compare Precision@10, nDCG@10, duplicates, coverage and measured latency |
| 3 · Measured model extension | Compare optional seed similarity, TF-IDF/embedding retrieval and bounded reranking if the baseline evaluation warrants it | Same independent examples, revisioned indexes and separate enable/compute budgets; usable rules when the model/index is disabled or unavailable |

Round one starts with locally computed, inspectable matching, without paid LLM ranking or analysis generation. Numeric weights and performance improvements are measured, not declared in advance. Explicit user exclusions and existing metadata filters are never silently relaxed; unknown years/citations/awards remain unknown and recency never substitutes ingestion time for publication. Fetching is not exposure, opening is not proof of reading, and dwell time is only an auxiliary signal. Recall applies only to a fully judged candidate pool. No recommendation quality acceptance or completed evaluation is claimed here; collaborative filtering, fine-tuning and unrestricted web retrieval remain outside the first two rounds.

## ANA-01: coherent paper analysis

Related: FR-10 through FR-12, 16, 31 and 34. The current implementation uses one prompt-constrained bilingual request to produce four connected explanations from obtained material.

| Work | Deliverable | Acceptance |
| --- | --- | --- |
| Provider and prompt | Server-only API, versioned narrative system instruction, streaming and timeout | One complete response; failures preserve source material and usage |
| Material and sources | Complete-body priority, complete-abstract fallback, real locators and up to eight actual page images | Truthful coverage/omissions/failures; legacy text does not imply image input |
| Jobs and budget | One-call owned jobs, personal daily allowance, durable bilingual cache and actual token accounting | Owner isolation, no duplicate counts or implicit retries; reads remain call-free |
| Personal operation | UI API/key/options, independent automation, task list and signed preview/confirm generation/regeneration/cancel | Write-only key, revision conflicts, idempotent intent, old-result retention and no running-call cancellation |
| Reading experience | Connected motivation, evidence, method and evaluation paragraphs | No claim cards; useful technical detail, bilingual layout and collapsed related sources |

Personal automation is persisted per account and independent of collection and publication verification. Controlled manual tests keep personal automation off. Preserve old successful readings, failed trials and billing history. Broader live-paper quality evaluation remains follow-up, without a mandatory extra review request in every job. The old paste/excerpt analysis panel stays deferred; the new settings/task UI is implemented.

## AI chat: text, images and single-paper context

Related: FR-15, 16 and 31–34. The independent destination supports direct/single-paper private multi-turn chat, streamed text, PNG/JPEG/WebP uploads, image-only questions, saved-image restoration, renames and short deterministic default names. Uploads/naming make no model call. Sends reuse personal settings, shared allowance and complete text/image history; unknown-network retries retain original images/submission identity. Desktop history is equal-height, long titles do not scroll horizontally, and owner changes clear private state.

Automatic figures default on and are captured for new chat/reading work. Complete acquired body text remains first, with at most eight actual whole-page images and recorded candidate/selected/omitted/failed pages. Legacy text is neither relabeled nor regenerated, and model image rejection never triggers a text-only resend. Uploads allow four images per turn, 8 MiB raw/2 MiB normalized each. Complete-history requests allow 24 images/16 MiB binary plus a separate 32 MiB JSON bound; excess fails explicitly.

This increment uses offline providers and synthetic browser checks with zero paid calls; current model/proxy visual compatibility and output quality remain untested live. FR-15 remains partial: the paper-chat locator has been withdrawn; web/multi-paper retrieval, finer figure segmentation and broader scientific Q&A quality remain follow-up. Supplied page images establish neither correct understanding nor full coverage. Material paths beyond arXiv need separate real catalog sample acceptance. Old successes/failures, private records and accounting are retained.

## Suggested two-person collaboration

For the first iteration, one contributor can implement DATA-01 and backend contracts while another implements source status, filters and result presentation. Agree on interfaces before separate work. REC-01 and ANA-01 can use the same split between service/data implementation and frontend interaction/integration. Claim the owner, status and file scope in the progress source; no person is assigned in advance.

This handoff may be completed on main. Subsequent features default to `feat/...` branches and checked PRs. See [development](development.md) for commands.

## Later work selected by demand

| Direction | Requirements | Verify first |
| --- | --- | --- |
| Bilingual reading, figures and expanded Q&A | FR-08, 11, 12, 14, 15 | Page/block comparison and selected-text translation are implemented. Verify live-model quality, glossaries, scan OCR and finer figure coverage |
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

A course demonstration should show the real model API flow, material acquisition, analysis, evidence checking and saving/export, plus failure fallback. Training/fine-tuning follows evaluation results. Slides, video and the submitted image must match the actual release.

## Current ANA-01 delivery boundary

The narrative-v1 delivery implements one full-material bilingual generation, connected four-section prose, optional related sources, basic format checks and persistent read-only cache projection. Keep thinking/streaming/long-wait choices and per-user request allowances with retained legacy accounting. Personal task/configuration/usage UI and pre-pagination metadata filters are implemented. Do not add mandatory semantic review or claim strict correctness from the AI-generated marker.

A saved real-API narrative-v1 success used full text and contains all four bilingual fields. That bounded result does not establish cross-field content quality. Further real-paper sampling, more robust complex-figure/very-long-text coverage and previously deferred independent paste/condition panels remain follow-up. Record actual outcomes in [progress](progress.md). Old strict-review failures and source-corrected/cross-model successes retain their original history. Implementation details belong in [architecture](architecture.md), [technical plan](technical-plan.md) and [development](development.md).

## Chat reply presentation

Chat reply formatting now includes Markdown/GFM and KaTeX with safe local rendering, original-source copy and responsive block scrolling; this is presentation work and does not establish live model answer quality.

## Conference follow-up iterations

- PR-A: timeline, URL sharing, quick filters, coverage and display zones are implemented; checks are recorded in progress.
- PR-B: add ASPLOS/ISCA/MICRO/HPCA/OSDI/SOSP/EuroSys official adapters in small batches and verify the ICLR location, then expand to AI/HPC/EDA/networking. Keep bounded change records by venue/edition/track/node, separating new data, changes and unavailable sources without projecting prior-year dates. Evaluate a second community source against actual gaps.
- PR-C: owner-isolated following with an explicit local-merge choice and revocable read-only calendar subscriptions. Start reminders with upcoming new-submission nodes and followed date changes. External calendar clients control polling; immediate refresh is not promised. Email/push remain separate.
