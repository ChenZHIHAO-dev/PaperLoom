# Recommendation and paper-analysis technical plan

Reviewed on 2026-12-08. This document defines planned work and acceptance checks for joint development. Actual completion and ownership belong in the [progress log](progress.md); stable FR identifiers are in [requirements](requirements.md).

## Starting point

| Area | Existing foundation | Main remaining work |
| --- | --- | --- |
| Acquisition | Configurable manual arXiv paging/increments/resume with version/field protection; bounded OSDI, ICML, AAAI and credentialed IEEE adapters | Completeness checks, additional editions, identity-conflict review and wider coverage |
| Recommendation | Topic filters, basic list order and device-local interests | Profiles, retrieval, filtering/ranking, reading history, feedback and evaluation |
| Analysis | Reading UI, editorial examples and one version-anchored excerpt card | Parsing, a real model provider, structured extraction, evidence review, cost and quality checks |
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

Keep CCF directories, conference editions, deadlines and quality signals in separate contracts. CCF entries retain official provenance, list revision and verification date. Conference dates retain official URL, timezone, precision, last check and change state. Award and Oral badges require edition-specific official evidence. Static catalogs must not claim live synchronization; unverifiable information remains pending. Quotas, quality filtering and award evidence remain planned. The conference module now supplies the CCF2026 directory, filtered pages and daily date caching, with an official ICML2027 adapter and clearly marked community coverage elsewhere. Unsupported quality filters in Discover still use Coming soon feedback.

Implementation references: `sources/config.py`, `sources/ingestion.py`, `sources/service.py`, `sources/scheduler.py`, `topics/catalog.py` and `feed/routes.py`. Recommendation baselines and evaluation remain owned by REC-01.

## REC-01: incremental recommendation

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

| Subproblem | First usable implementation | Comparison and acceptance |
| --- | --- | --- |
| Profiles/cold start | Direction, keywords and optional seed papers in a structured profile | Bilingual terms, multiple interests, exclusions and edits; no prior feedback required |
| Retrieval | Lexical title/abstract baseline alongside topic/time baselines | Compare TF-IDF, embeddings or candidate unions on the same collection and examples |
| Filtering/deduplication | Source scope, stable paper families, exclusions and seen/read state | Revisit and undo; explain filters and prevent versions from taking duplicate slots |
| Ranking | One reproducible content-matching strategy; configurable date signals | Compare small-set reranking, adjacent topics and diversity; log raw scores and composition rules |
| Feedback | Exposure plus reversible save/relevant/irrelevant/later events | User, paper, strategy revision, position and time; dwell time is an auxiliary signal |
| Reasons/fallback | Actual matching directions, keywords or seed papers | Basic results survive semantic-service outages; relevance is separate from research quality |

Start with content-based recommendation and evaluate feedback learning after collecting data. Embedding caches record model revision, dimensions, preprocessing and paper version; changing vector spaces requires reindexing. Rerank bounded candidates. Reading generation does not run for every feed request.

### Recommendation evaluation

Plan an initial set of at least three research directions with at least twenty query–paper judgments each; this is a target, not a completed experiment. Label relevant/adjacent/unrelated and reasons to read, retaining examples outside tuning. Compare topic/time, lexical, semantic and reranking strategies using Precision@K, nDCG@K, duplicates, topic coverage, latency and resources. Choose defaults from observed failures and tradeoffs.

## ANA-01: analysing one paper

```mermaid
flowchart TD
    I[Paper ID and material revision] --> M[Acquire and inspect parsing]
    M --> B[Sections / blocks / figures / tables / locators]
    B --> G[Scoped structured generation]
    G --> C[Schema and locator validation]
    C --> H[Claims / numbers / conditions review]
    H --> O[Reading card beside original material]
    C -->|Insufficient material or failure| S[Original abstract and explicit state]
```

| Output | Question | Evidence to preserve |
| --- | --- | --- |
| Abstract overview | What is studied and contributed? | Abstract source/scope, separate from full-text analysis |
| Problem/motivation | Why this problem, and what observation supports it? | Relevant paragraphs, motivating examples or figures |
| Method | Core idea, components, inputs/outputs and operation | Method sections, algorithms, equations/figures and locators |
| Experimental design | Models, data, hardware, workload, baselines and metrics | Settings/tables; proof or analysis for theoretical papers |
| Results | What follows under which conditions, including ablations? | Values, units, comparison targets and sources |
| Scope/limitations | What authors state and what the system infers | Original evidence and inference labels; unknowns retained |

The existing four-question UI can initially hold this information, separating design and results within evaluation. Agree on contracts and paper examples before adding new panels.

### Backend steps

1. **Material:** record paper version, source hash and scope; extract stable block/section/figure/table IDs. Distinguish PDF indices from printed pages. Insufficient parsing stops further analysis at the available scope.
2. **Provider:** connect one server-side model API with explicit material scope, schema and model/prompt revisions. Validate abstracts/excerpts before whole papers. Model execution can be separate from the web server.
3. **Fields:** text, state and evidence IDs accompany facts. Numeric results retain metrics, units, baselines and conditions. Distinguish not fetched, not extracted, not reported and failed.
4. **Checks:** validate schema, evidence IDs, version and text occurrence, then assess support. A matching quotation does not itself prove the claim.
5. **Tasks:** cache by paper/material revision, language, depth and model/prompt revisions. Merge duplicates; record usage, budgets and failure. Bound retries and check existing task/billing state after timeouts.
6. **UI:** link to the abstract or original block. Separate author reports, system explanations and personal notes. Retain sources and completed results on failure.

During development, `nature-paper-card` can guide the problem/evidence/method/evaluation inventory and `nature-reader` can guide locators. Runtime providers, contracts and tasks still need product implementation.

### Analysis evaluation

Plan roughly ten clearly sourced examples spanning systems, models, benchmarks, theory, missing abstracts, failed table extraction and version changes. Manually check problems/methods/evaluation, every displayed number, conditions and locators. Record evidence coverage, unsupported claims, misplaced citations, invented missing fields, tokens/cost and latency. Fix unsupported numbers and version mismatches in known regression examples before release. Update sample counts and outcomes as work is performed.

## Collaboration and interfaces

| Task | Backend scope | Frontend/integration | Completion |
| --- | --- | --- | --- |
| DATA-01 | Sources, identity/version handling, persistent increments | Coverage and missing-field/job states | Resumable, traceable acquisition preserving user records |
| REC-01 | Independent recommendation service behind the existing feed | Interests, feedback, reasons and history | Reproducible strategy comparisons, fallback and revisit |
| ANA-01 | Analysis/provider service, source blocks, validation/cache | Scope, progress, structured reading and locators | One real provider plus reviewed examples |

New analysis/feedback APIs are proposed contracts. Agree on fields, states, errors and anonymous examples before implementation; retain existing feed, paper and source consumers. Rendering stays independent of the ranking model.

Once DATA-01 has a minimal contract, REC-01 and ANA-01 can progress in parallel. Shared migrations, types and interfaces require compatible changes. Record outcomes and next steps in the single progress source; this document maintains technical design and acceptance checks.
