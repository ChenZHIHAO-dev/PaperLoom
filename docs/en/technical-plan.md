# Recommendation and paper-analysis technical plan

Reviewed on 2026-12-08. This document defines planned work and acceptance checks for joint development. Actual completion and ownership belong in the [progress log](progress.md); stable FR identifiers are in [requirements](requirements.md).

## Starting point

| Area | Existing foundation | Main remaining work |
| --- | --- | --- |
| Acquisition | Configurable manual arXiv paging/increments/resume with version/field protection; bounded OSDI, ICML, AAAI and credentialed IEEE adapters | Completeness checks, additional editions, identity-conflict review and wider coverage |
| Recommendation | Topic filters, basic list order and device-local interests | Profiles, retrieval, filtering/ranking, reading history, feedback and evaluation |
| Analysis | Full-text-first bilingual API, coherent four-section reading, basic checks and cache; qualified legacy results preserved | Broader live-paper sampling, visual figure/table understanding and richer interactions |
| Operations | Web/API, accounts, bookmarks/notes, citation export, Docker development and images | Persistent tasks, migrations and observability for the core features |

Recommendation and paper analysis are the two core tracks. Reliable acquisition and identity checks are shared prerequisites. Storage, tasks, budgets and evaluation support these tracks.

## References checked

| Reference | Observed mechanism | Use for PaperLoom |
| --- | --- | --- |
| [PaperDance description](https://paperdance.org/about) | Describes lexical/semantic retrieval, time signals, feedback profile updates and shared abstract-card caching | Learn interest entry and reversible feedback; this is a product description, not a source-code or effectiveness audit |
| [arxiv-sanity-lite](https://github.com/karpathy/arxiv-sanity-lite/tree/d7a303b410b0246fbd19087e37f1885f7ca8a9dc), [compute.py](https://github.com/karpathy/arxiv-sanity-lite/blob/d7a303b410b0246fbd19087e37f1885f7ca8a9dc/compute.py), [serve.py](https://github.com/karpathy/arxiv-sanity-lite/blob/d7a303b410b0246fbd19087e37f1885f7ca8a9dc/serve.py#L120) | TF-IDF features, tag-based LinearSVC ranking and inspectable term weights | A lightweight content-based comparison with explicit feedback |
| [Papers-Go score.py](https://github.com/cyhcyh/Papers-Go/blob/b62fd63fd6b3a1bc58cf5c360fa97f7e8c79d915/backend/app/pipeline/score.py) | Separates interest matching, bounded candidates, seen-state exclusion and group interleaving; distinguishes ingestion from public dates | Learn module boundaries and compare our own settings rather than copying weights |
| [Papers-Go read.py](https://github.com/cyhcyh/Papers-Go/blob/b62fd63fd6b3a1bc58cf5c360fa97f7e8c79d915/backend/app/pipeline/read.py) | Structured reading fields, chunked material, evidence-text matching and task flow | Learn source-scope and validation steps, then review whether evidence supports each claim |
| [Sentence Transformers retrieval/reranking guide](https://sbert.net/examples/sentence_transformer/applications/retrieve_rerank/README.html) | Retrieve candidates first, then CrossEncoder-rerank a small set | Optional semantic components evaluated for quality and cost |

These are references, not implemented PaperLoom features. arxiv-sanity-lite declares MIT; the inspected Papers-Go revision declares AGPL-3.0. This work reviewed mechanisms without copying their code. Record origin, revision and license when actually reusing code or assets.

## DATA-01: a reliable candidate collection

Eight concrete embodied topic presets, existing-record filters and publication-evidence states are implemented as application keyword rules. Categories follow the [arXiv taxonomy](https://arxiv.org/category_taxonomy); Boolean queries and optional publication fields follow the [API manual](https://info.arxiv.org/help/api/user-manual.html). A separate cached Crossref/DBLP stage now links publication bibliographies with identity evidence and conflict states. When an existing ICML/year hint selects a registered PMLR 2023/2024/2025 catalog, the actual title/authors must match its official record; a hint alone is not evidence.

Round one implements manual scoped ingestion, pagination/resume, classified counters, keyword rules and bounded platform integration; see [usage](usage.md). Persisted rolling schedules, per-source paging and publication linkage extend that foundation; a 300-paper development acceptance scope now covers provider resilience and conservative identity merging. Broad completeness and fuzzy identity resolution remain extensions.

The [official arXiv API manual](https://info.arxiv.org/help/api/user-manual.html) documents queries, paging, versions and dates. Complete one selected scope before expanding coverage.

1. **Scope and increments:** configure sources, categories/venues and date ranges. Persist cursors, watermarks and outcomes. Use overlapping scans with stable-ID/version merges and resume interrupted work. Keep submission, update, announcement and ingestion dates separate.
2. **Identity and fields:** link arXiv IDs, DOIs and source IDs. Preserve field provenance, author completeness and conflicts. Queue fuzzy title matches for review. Keep acceptance distinct from preprint publication.
3. **Available material:** track metadata, abstract, HTML and PDF separately. Obtain permitted full text on demand; validate response type, signatures, size, identity and parsing quality. Keep bibliography/abstract access when full text is unavailable.
4. **Serving candidates:** publish verified records and material states. Search and recommendation read local data; browsing does not fetch upstream material per paper.

First checks cover new/duplicate records, older/newer versions, missing abstracts, cross-source duplicates, timeouts and interrupted jobs. Record accepted, duplicate, missing-field and failed counts. Continuous polling is implemented for the configured scope while the container runs; full multi-edition coverage remains planned.

### Collection budgets and curated selection

Verified on 2026-12-08: each selected source reads at most `page_size × max_pages` candidates per run, default `50 × 3`. This limits one execution, not daily growth or database size. Matching configuration reuses a frozen task and continuation reads subsequent pages. Job counters accumulate across continuations. `imported` includes inserted, updated and unchanged records; new records are counted by `stats.inserted`. Scheduled unfinished scopes continue after roughly one minute; completed scopes wait for the configured interval. Display candidates, new records, updates, duplicates and filtered records separately; do not describe a paging budget as a number of high-quality papers.

Directions use application lexical rules with a union across selected topics, followed by include/exclude terms. arXiv initially looks back 30 days and completed increments retain a two-day overlap. Fixed-edition catalogs scan snapshots without date-window filtering. Date controls must explain selected-source semantics. Current catalog order preserves insertion order; citation, Best Paper and Oral quality ranking are not implemented. Raw OpenReview venue labels are not a completed award classifier.

Future limits separate candidate retrieval, verified insertion and recommendation display: per-source daily candidate budgets, a global daily insertion quota and a cumulative backfill cap, all preserving checkpoints when exhausted. Separate recent relevant papers from historical classics. The latter can use traceable citation data, official award/Oral records and reviewed seeds. Compare citations by year and topic; record relevance, recency, diversity and quality signals separately. Daily Top K is a presentation policy, not unconditional deletion of other metadata; preserve saved items and notes.

Keep CCF directories, conference editions, deadlines and quality signals in separate contracts. CCF entries retain official provenance, list revision and verification date. Conference dates retain official URL, timezone, precision, last check and change state. Award and Oral badges require edition-specific official evidence. Static catalogs must not claim live synchronization; unverifiable information remains pending. Quotas, quality filtering and award evidence remain planned. The conference module now supplies the CCF2026 directory, filtered pages and daily date caching, with official ICML, ICLR and MLSys 2027 adapters and marked community coverage elsewhere. Cross-field tags, device following, server-side planning order and single/merged calendars belong to the conference module. Unsupported quality filters in Discover still use Coming soon feedback.

Implementation references: `sources/config.py`, `sources/ingestion.py`, `sources/service.py`, `sources/scheduler.py`, `topics/catalog.py` and `feed/routes.py`. Recommendation baselines and evaluation remain owned by REC-01.

## REC-01: incremental recommendation

This is a development plan, not an implemented recommender. `/feed` currently preserves catalog order for `recommended` and sorts saved `published_at` values for `latest`, after applying real metadata/topic filters. The web interest selection is device-local; `/topics/preferences` already stores account topic IDs, but the page does not use that API. Canonical identity and account-owned saves/notes are also available. Reuse these contracts rather than rebuild collection, filters or the library.

```mermaid
flowchart LR
    P[Direction / keywords / seeds] --> U[Editable interest profile]
    D[Verified paper collection] --> C[Lexical and optional semantic retrieval]
    U --> C
    C --> F[Scope / version / reading-state filters]
    F --> R[Ranking and adjacent-topic exploration]
    R --> V[Feed and actual matching reasons]
    V --> E[Explicit feedback and evaluation]
    E --> U
```

| Round | Planned delivery | Exit checks |
| --- | --- | --- |
| 1 · Usable local baseline | Account directions, include keywords and exclude keywords; reproducible topic/lexical ranking with actual reasons, alongside unchanged catalog/latest modes | Own-profile persistence and revision conflicts; deterministic full ranking before pagination; canonical deduplication, filters and honest cold-start/empty states; zero model or source calls while browsing |
| 2 · Feedback and independent evaluation | Actual exposures, open/read distinction and reversible relevant/irrelevant/later feedback; compare the rule baseline on a frozen labelled set | Idempotent owner-scoped events; undo/revisit and small-pool recovery; independent judgments, measured ranking/coverage/latency and documented failure cases |
| 3 · Optional model comparison | Seed-paper similarity, TF-IDF/embedding candidate comparisons and a bounded reranker, when the earlier evaluation justifies them | Same independent pool and evaluation; versioned indexes, bounded compute, separate enable/budget controls and working local fallback |

### Round one contract

Extend the existing account topic preference into one authoritative recommendation profile with directions, include/exclude terms and an optimistic revision; do not keep two independently writable topic copies. Offer an explicit import of this device's interests instead of silently copying them at login or between accounts. The session determines the owner for every profile/cache operation, including administrators. Clear account drafts and pending reads on logout or identity changes. Guests retain catalog/latest browsing; signed-in users with an empty profile get a labelled baseline and an optional setup entry, without invented interests.

Rank only public indexed title, original abstract, tags and stable topic IDs. A versioned `lexical_v1` strategy normalizes Chinese/English terms, performs explicit phrase/token matching and combines recorded topic/field hits with an optional separately reported recency component. Profile directions/include terms are positive ranking signals; explicitly selected any/all-topic filters and Only my interests retain their declared filtering role, and exclude terms are hard conditions. Cap repeated-term contributions. Version the normalization, parameters and tie-break; choose numeric weights using development examples instead of declaring them already optimal. Each reason names an actual matched direction or term/field. A relevance score is not a scientific-quality score, acceptance probability or generated reading.

Reuse existing source/publication/topic constraints as hard filters before ranking. Reuse canonical paper IDs and aliases so versions or acquisition channels do not occupy duplicate slots. Unknown citation counts, recognition and formal publication years remain unknown; do not infer awards from titles or treat absent metadata as zero. Recency uses a documented public date and date kind, never ingestion time disguised as publication. Missing dates do not acquire a freshness bonus. Unrestricted searches continue to retain preprints without a verified venue.

Expose the actual strategy revision, profile revision, catalog revision, fixed ranking time, matching reasons and the existing total/offset/limit contract. The same frozen inputs reproduce the same order; apply a canonical-ID tie-break and paginate after ranking. Profile/filter/catalog changes start a new result batch rather than silently reordering subsequent pages. Sparse matches retain an explicit empty/limited state; optional broader exploration is separately labelled and cannot bypass hard exclusions or venue/year/quality filters. A feed read uses no model, new full-text acquisition or personal notes/chat contents. Source schedules and analysis automation/allowances remain independent.

### Round two feedback and evaluation

Fetching a page is not an exposure. Send a bounded visibility event only for a card actually displayed, deduplicated by owner, recommendation batch and paper, with strategy/profile revisions, position and time. Opening a detail is an `open`, not proof of reading; retain an explicit read/unread control. Relevant, irrelevant and later states are reversible. Preserve existing saves/notes and do not interpret unsaving, opening or leaving a page as a negative judgment. Keep suppression/revisit rules inspectable and allow showing previous items; a small catalog must not silently relax hard user filters. Dwell time is optional auxiliary evidence, not a training label by itself.

Build a frozen initial target of at least three research directions and twenty query–paper judgments per direction, including cold start, bilingual terms, embodied topics, exclusions and missing metadata. These are planned judgments, not completed results. Record relevant/adjacent/unrelated labels and reasons; split by query/profile so held-out evaluation examples do not tune weights. Unjudged items are unknown, not negative. Report Precision@10, nDCG@10, canonical duplicate rate, direction coverage and p50/p95 latency with corpus size/hardware; report Recall@K only against an exhaustively labelled candidate pool, not as whole-catalog recall. Compare unchanged catalog/latest and the local rule strategy on identical inputs. Mechanism tests and illustrative fixtures cannot establish recommendation quality; publish observed tradeoffs before selecting the default.

### Round three boundary

Add semantic retrieval or a small-candidate reranker only after a measured local baseline exists. Public feature/index caches record paper/content revision, preprocessing, model revision and dimensions; a vector-space change requires reindexing. Keep user profiles, feedback and response caches owner-scoped. Bound candidate counts and compute, enable external/local model strategies separately from analysis, and retain the rule strategy when a model/index is disabled or unavailable. Do not use the paper-analysis API for each feed request. Collaborative filtering, fine-tuning, unrestricted web retrieval and guaranteed research-quality scoring are outside the first two rounds.

## ANA-01: analysing one paper

```mermaid
flowchart TD
    I[Paper identity and material revision] --> M[Acquire complete public body]
    M -->|Unavailable| A[Complete abstract with fallback reason]
    M -->|Available| G[System prompt plus one bilingual generation]
    A --> G
    G --> C[Complete JSON and required prose checks]
    C --> P[Persist coherent four-section reading]
    P --> O[Read cached Chinese or English with related sources]
    C -->|Transport or format failure| F[Persist safe failure without automatic repeat]
```

| Section | Narrative order |
| --- | --- |
| Motivation | Background → existing difficulty → reason for the work |
| Problem evidence | Author-reported observation/analysis → exposed gap → design implications |
| Method | Core idea → inputs/processing/output → mechanisms → assumptions and limits |
| Evaluation | Tasks/setup → baselines/metrics → reported findings → limits/failures |

Each section is planned and written as a connected explanation with natural paragraphs, no numbered atomic claims and no fixed paragraph/character quota. Experiment conditions belong in the explanation where useful; a separate structured conditions panel remains deferred. Preserve theory versus simulation versus deployment, experimental actors, comparison scope and uncertainty through the system instruction.

### Backend steps

1. Freeze paper version, source hash, complete acquired text and actual HTML/PDF locators. Fall back only to an acquired complete abstract when body acquisition fails.
2. Send one request using the versioned narrative system policy and all material as user data. Generate Chinese and equivalent English together; keep thinking and streaming options.
3. Parse a complete JSON response and require all four bilingual prose fields. Resolve optional known source IDs to exact source text, dropping invalid references without dropping otherwise usable prose.
4. Save the original response, safe diagnostics, usage and owner-visible bilingual result. No `facts` contract, automatic numerical/semantic gate, minimum length or mandatory second review applies to the narrative workflow.
5. Project cached Chinese/English without new requests. Preserve successful legacy readings, old failures, private records and actual model-call ledgers.

### Analysis evaluation

Check coherent prose, useful method/evaluation detail, both language projections, truthful scope/fallback, source expansion, success/failure progress and persistence. Exercise complete-body and complete-abstract fixtures, missing fields, unknown references, transport interruption and budget exhaustion. A source-scope or format failure is still a failure. Known semantic examples guide the prompt rather than form a strict publication gate. Offline fixtures do not measure real model quality; live trials and their tokens/latency are reported only when actually authorized and run.

## Collaboration and interfaces

| Task | Backend scope | Frontend/integration | Completion |
| --- | --- | --- | --- |
| DATA-01 | Sources, identity/version handling, persistent increments | Coverage and missing-field/job states | Resumable, traceable acquisition preserving user records |
| REC-01 | Independent recommendation service behind the existing feed | Interests, feedback, reasons and history | Reproducible strategy comparisons, fallback and revisit |
| ANA-01 | Personal analysis/provider service, source blocks and format/cache | Owner settings/tasks, progress, narrative reading and locators | Single-call bilingual persistence, isolated accounts and sampled real-provider quality |

The round-one analysis API is implemented as documented in architecture; feedback APIs remain proposed contracts. Agree on fields, states, errors and anonymous examples before implementation; retain existing feed, paper and source consumers. Rendering stays independent of the ranking model.

Once DATA-01 has a minimal contract, REC-01 and ANA-01 can progress in parallel. Shared migrations, types and interfaces require compatible changes. Record outcomes and next steps in the single progress source; this document maintains technical design and acceptance checks.

## ANA-01 runtime and migration boundary

`narrative-v1` is the single current generation path. `narrative.py` loads the actual `policies/narrative.md` system policy and hashes it into cache identity. The contract is `sections.problem/evidence/method/validation`, each with `text_zh`, `text_en` and optional `source_ids`. One request receives all acquired body text; only body acquisition/parsing failure permits complete-abstract fallback. Basic JSON/nonempty checks guide publication without claiming exhaustive factual judgment.

My manages each owner's database-only API profile, allowance, signed task actions and token statistics. Saved configuration applies immediately without environment changes; all new accounts start without a connection/key. Advanced output-parameter and model-proxy options are personal, and no system proxy is inherited. A preview binds configuration/task/material revisions and expires in ten minutes. Confirmed manual work survives allowance/switch edits; provider/material changes require a fresh authorized preview.

Ownership filters apply before lookup, dispatch, cache reuse and accounting. Regeneration retains prior success until a new success exists. Reads and locale projection stay free of model calls and writes; failures are not silently retried. Existing successes, failures, private records and charges remain readable as data, without the retired strict executor or repair commands.

Old deployment model variables can be frozen into personal profiles only through the explicit one-time upgrade tool; it preserves personal overrides and closed switches and creates no task or network call. Fresh deployments use the UI directly. Setup/upgrade procedures are in [development](development.md#ana-01-model-configuration) and [deployment](deployment.md#analysis-runtime-configuration); storage/status contracts are in [architecture](architecture.md#ana-01-background-analysis-and-public-reading). A separate paste-material reading panel and broader live-paper quality sampling remain extensions.

## From quick reading to a research collection

For example, screen MoE load-balancing papers by topic, year, venue and original abstract. Save candidates under AI Infra / MoE / Expert placement and request reviews for the papers selected for reproduction. Resume each topic at the last paper with open questions and experimental evidence.

### Product references

| Reference | Published approach | PaperLoom design choice |
| --- | --- | --- |
| [PaperDance](https://paperdance.org/about) | One screen per paper. A shared card generated once from the abstract, with English source text | Retain originals. Any future public card needs separate rights, compute and budget. Keep personal reviews private |
| [Papercut](https://github.com/rajatady/Papercut) | On-device models prioritize the current and nearby papers and demote skipped ones | Prefetch lightweight metadata and existing content only. Swiping must never spend personal API credits |
| [Zotero](https://www.zotero.org/support/collections_and_tags) | Hierarchical, overlapping collections plus tags | Start with one folder per record. Later allow multiple references to the same paper, notes and position |
| [Semantic Scholar](https://webflow.semanticscholar.org/faq/what-are-research-feeds) | Per-folder feeds use saves and explicit negative feedback | Opt into topic feeds separately. Skipping a page should only affect position |
| [Elicit](https://support.elicit.com/en/articles/14759154-systematic-reviews-in-elicit) | Screen abstracts, optionally screen full text, define extraction columns and inspect supporting quotes | Select papers and questions before extracting evidence. Leave unreported hardware unknown |

### Current behavior

Ingestion stores metadata and available abstracts. Chinese blurbs and personal reviews are separate. Details prefer a current owner result and support existing public results. Without a review, show original sentences, an abstract or a labeled excerpt. Metadata-only records point to the source or PDF association. Keyword matches are navigation aids. Switching language, opening, saving and drafting questions do not invoke a model.

Catalog analysis retains single-paper preview, confirmation and personal allowances. Each card draft handles one confirmed note or source URL. Candidates never schedule model jobs.

### Proposed sequence

1. Resume quick reading inside a collection. Page by owner, folder and descendants. Bind cursors to filters and stable paper IDs, restore the last paper and support undo. Measure large collections before tuning indexes and prefetch.
2. Link each research question, prior limitation, mechanism, experiment, ablation and remaining limitation to source passages. Leave details unknown if the abstract omits them. Figure claims require visual material. Compare methods, GPU counts and models, interconnects, baselines and metrics.
3. Before a selection runs, show cache hits, missing material, eligible count, estimated requests and caps. Skip completed and pending items. Allow cancellation before dispatch. Scope reuse by owner, paper and material version, template, model configuration revision and language projection. Mark stale results and require confirmation before replacement.
4. Consider public short cards only after measuring repeat demand. Restrict input to permitted public abstracts, key by canonical paper ID, abstract hash, template, language and model revision, cap daily additions and fall back to original text. Keep private PDFs, notes and credentials out of this queue.

With automation off, browsing 20 papers, saving five and confirming two uncached single-request bilingual reviews plans two generations. Chat, translation and retries are separate. Cost depends on input length and provider pricing.

[DeepSeek API](https://api-docs.deepseek.com/) fits the personal provider flow. [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source) is a possible future option for eligible users of local or self-hosted clients. A remotely hosted service requires separate review through the official program. Identity and inference authorization are distinct. No integration exists here. Never upload Codex sign-in files or session credentials.
