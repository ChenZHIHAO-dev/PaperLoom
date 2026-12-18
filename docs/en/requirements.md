# Product requirements

[中文](../zh-CN/requirements.md) | [English](../en/requirements.md)

PaperLoom supports computer-science paper discovery and reading. Its main flow is **discover/search → source checking and reading → save/notes → citation export**. Mobile emphasizes screening; desktop emphasizes methods, evidence and experiment conditions.

This table defines FR-01 through FR-36 and their acceptance scope. Current implementation status is maintained in [progress](progress.md), generated from [progress.json](../progress.json).

## Current scope and core gaps

The application foundation, administrator/personal records and curated reading examples are usable. Source integration supports persisted rolling schedules, unified computing/embodied directions, platform paging/checkpoints, fixed OSDI/ICML catalog snapshots and Crossref/DBLP publication bibliography links. Conservative cross-source identity merging, provider cooldowns and bounded development acceptance are implemented. ANA-01 supports full-text-first bilingual analysis, complete-abstract fallback, personal API/settings/allowance management, confirmed generation/regeneration, pending cancellation, owned caches and token accounting. Independent AI chat adds private text/image conversations, renames and bounded paper page images with optional single-paper context and shared personal accounting. Discovery has real advanced metadata filters; broader fresh-paper model quality evaluation, broad coverage, fuzzy identity resolution, personalized recommendation and broad scientific-quality acceptance remain pending.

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

## Source configuration acceptance

All selected sources share `max_candidates` for each run/resume: a strict integer from 1 to 2000, default 150, counting raw duplicates, filters and invalid candidates. It is independent of the optional new-canonical-paper allowance. Page turns rotate between sources; an indivisible native cursor page may underfill the cap without skipping its tail. Existing frozen jobs and saved schedules retain legacy keys/checkpoints until an explicit new Start/Save. Compact source, schedule and verification controls retain labels, validation errors, current cooldowns and expandable provider diagnostics.

## ANA-01 acceptance scope

The default narrative-v1 workflow uses one API request to generate coherent Chinese/English explanations for motivation, problem evidence, method and evaluation. Natural paragraphs should explain the actual mechanism and experiment-to-result relation; fixed paragraph counts, minimum characters and atomic claim lists are not required.

Use complete acquired body text whenever available. Only body acquisition/parsing failure permits complete-abstract fallback, with scope and reason preserved in metadata. Never use a model failure to replace a usable body with an abstract. Original titles, abstracts and quotations stay in their original language.

System instructions constrain source faithfulness, experiment actors/conditions, quantities, uncertainty and JSON format. Publication requires complete parseable JSON and all four nonempty bilingual prose fields. Optional source IDs resolve to actual frozen text; invalid IDs are dropped privately. There is no mandatory second review, per-number/comparison gate or scientific-verification claim. The backend retains AI-generated provenance; the reading view uses connected paragraphs with related text collapsed per section, without the removed generation/scope disclaimers.

Acceptance checks coherent content, useful method/evaluation explanations, correct language selection, truthful material scope, source links, progress/failure states, persistence and zero new calls on refresh/reopen/language changes. Existing qualified same-material results, old failures, private data and actual-call ledgers are preserved. Offline tests establish mechanism only. One real-API narrative-v1 full-text result has all four bilingual fields saved; broader real-paper content quality still needs sampling. Current outcomes live in [progress](progress.md), program contracts in [architecture](architecture.md), and commands in [development](development.md#ana-01-model-configuration).

## Text, image and single-paper chat acceptance

The independent destination supports direct questions, an optional paper, private multi-turn history, streamed text and PNG/JPEG/WebP images. Allow four images per turn and 8 MiB per raw file, image-only questions, private previews/enlargement, removal and saved-image restoration. Uploads and renames make no model call or request charge. Default names are short and deterministic; manual renames work during generation and retain drafts on title-revision conflict.

Complete acquired body text always takes priority; only acquisition/parsing failure permits complete-abstract fallback. Personal `read_paper_figures` defaults true and is captured for new work. Chat and four-section readings can include actual whole-paper-page images, at most eight pages; direct uploads are independent. Each normalized image is at most 2 MiB. Complete-history requests allow 24 images/16 MiB binary data plus a separate 32 MiB JSON limit. Excess fails explicitly without truncation. Per-turn/result manifests retain actual images, candidate/selected/omitted/failed pages and reasons. Legacy null never implies visual input; old results are not regenerated automatically.

Each send authorizes one request using the owner's saved model profile and shared UTC allowance. Reads, restoration, event reconnection and language changes make no new request; historical messages keep their language. Unknown sends use an idempotent submission identity, failures do not retry automatically, only unsent work can be cancelled, and inactive deletion clears message/context text while retaining accounting. Isolate all conversations, messages, configuration and usage by owner, including administrators. Chat usage is separately selectable, counted once and excluded from today's analyzed-paper count.

Sends retain complete text/image history. Explicit retries after unknown network outcomes keep original text/images/submission identity. Owner changes clear private files, URLs and drafts and abort uploads. Model image rejection never triggers a text-only resend. Restoring messages/images is read-only and does not translate history.

Source-aware free-text instructions are not strict factual verification. FR-15 remains partial: image input and bounded figure pages are supported, but web search, multi-paper retrieval, guaranteed evidence locators and broader scientific Q&A remain unfinished. Paths beyond arXiv do not establish actual full-text/visual acceptance for every source. This increment uses offline checks and zero paid calls; current model/proxy visual compatibility and content quality remain untested live. See [progress](progress.md) for actual results.

## Personal management and filtering acceptance

Each authenticated account can save its own model connection/key, per-day request allowance and generation options, independently toggle personal automation, inspect/filter its jobs and usage, and explicitly preview/confirm generation, regeneration or pending cancellation. The database is the only runtime model-configuration source; new users, including other administrators, receive no shared key. Legacy environment settings require a separate explicit one-time migration and do not configure current requests. GET never returns a saved key, saves preserve automatic state, configuration revisions prevent stale writes, and no environment edit/container restart is required.

Accept owner-isolated jobs/results/usage, idempotent ten-minute action intentions, retained old successful output during new work, no automatic repeat of a failed/uncertain sent call, and no cancellation of a running provider call. Actual attempts are not counted again through caches/ledgers; unknown tokens remain unknown and no monetary bill is invented. Personal automatic scans remain independent of collection and publication-verification switches. The older paste/excerpt panel and account invitations remain deferred. Username/password registration creates reader accounts and can be disabled at deployment.

Discovery filters must combine explicit any/all topic semantics with recorded venue type/names, formal publication years, minimum citations and explicit Best Paper/Oral fields before pagination. Unknown citations are not zero; preprint years and paper text cannot manufacture formal years or awards. Show coverage, applied conditions and honest empty results, with correct reset/apply/page behavior and no upstream enrichment caused by browsing.

The core analysis flow and personal management are implemented; one saved real-paper success does not establish quality across fields. Further content sampling, more robust complex-figure/long-text coverage and the previously deferred independent paste/condition panels remain follow-up in [progress](progress.md).

## Chat reply presentation

Reply presentation supports Markdown/GFM and dollar-delimited mathematics for saved and streamed assistant text, retaining original-language text and copy source. Long blocks remain contained on mobile, old-message reading is not hijacked by streaming, and render failures retain plain text. Presentation alone must not generate or charge a request.

Paper-chat source navigation is withdrawn at the user's request. Existing four-section related passages still work, including display-only original-formula typesetting. Compact chat presentation and a reversible desktop sidebar visibility control must preserve actual material provenance in storage, prior conversations/images, personal drafts and all billing semantics.


Chat also supports owner-private PDF, UTF-8 TXT/Markdown and DOCX attachments, four per turn with a 10 MiB/200,000-character limit each. Preserve complete extracted text in request history/identity; reject unreadable/encrypted/empty/oversized files. Document-only sends are explicit model actions; upload/preview/remove are model-free. The input embeds plus/arrow controls, omits counters/help, sends with Enter and inserts a newline with Shift+Enter while protecting IME/repeated keys. Explicit unknown-send retry remains separate.
