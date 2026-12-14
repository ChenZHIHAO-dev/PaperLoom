# User guide

[中文](../zh-CN/usage.md) | [English](../en/usage.md)

This page covers current operations. See [development](development.md) for startup and [progress](progress.md) for remaining work. Open the site supplied by its maintainer, or start locally and visit `http://127.0.0.1:5173`.

## Account and navigation

Guests can browse, search, open papers and view conference dates. Saving, private notes and citation export require login. Only the configured administrator account is available; registration is closed. The deployment maintainer shares credentials separately.

Desktop navigation and the mobile dock contain Discover, Saved, Conferences and My. On mobile, downward scrolling hides the dock; upward scrolling or returning to the top restores it, including inside paper dialogs. Tab navigation also reveals it.

## Discovery and filters

1. Browse cards in Discover and select a topic.
2. Switch between catalog and latest order. Mobile sorting uses a sliders icon; topics scroll horizontally. Filters supports multiple topics, matching any selected direction on the server before pagination.
3. Open a title/cover for detail or use the bookmark icon to save.
4. Lists show 50 records per page with previous/next and page jumps above/below results. Totals cover the full filtered collection. Topic/sort/interest changes reset to page one, while saving retains the current page.

Catalog order preserves local catalog/insertion order; citation and personalized ranking are not integrated. Topic intersections, venue/year and quality controls show Coming soon without changing the active filters. A fresh instance contains 14 examples, and refreshes can change the collection. Covers are application schematics; source figures are not integrated yet.

## Search

Submit a title, author, arXiv ID or keywords in the top search box. Search reads local titles, abstracts, curated summaries, authors and tags; every whitespace-separated term must match literally, ignoring case. Choose All indexed fields or Title only. Results include the actual matched field and a bounded excerpt with highlighted terms, plus paginated totals. A FlashAttention hit may be a baseline comparison, verification target or implementation mention; matching alone does not establish that the paper adopted the method. Generic attention text does not match the compound term FlashAttention. Full-text relation extraction, DOI lookup, semantic retrieval and broad online search remain unimplemented.

## Paper detail

The paper identity and close button remain fixed at the top while the body scrolls. Open reader is reserved for a later dedicated reading page and currently shows Coming soon; abstracts, source links, bookmarks and notes remain available.

| Area | Use |
| --- | --- |
| Technical reading | Inspect motivation, problem evidence, method and validation, with related original passages |
| Abstract and source | Compare the original abstract/excerpt and open its source; records without an abstract remain bibliographic |
| My notes | Sign in, edit/save your understanding and refresh to confirm persistence |
| Original/PDF | Open source material; selected reviewed examples also have version-specific PDF page links |
| Experiment conditions | Display models, hardware, workloads and metrics only when supported, with source links |

Existing reading content includes curated examples. The PagedAttention card covers selected v1 sections with four locators, rather than a completed analysis of every paper. Imports can be marked awaiting analysis; the four Technical review fields display background full-text-first analysis with complete-abstract fallback. Curated records remain stored and are not presented as model output.

## Saving, notes and export

- Sign in and use the bookmark to save or unsave a paper.
- Saved shows all saved papers or those with notes. Open an entry to continue reading.
- In My notes, edit and save. Saving a note also saves the paper; notes are private to that account.
- Download BibTeX from detail/Saved. The backend export API also supports RIS. One-click Zotero synchronization is not implemented; files support manual import, whose actual compatibility example still needs verification.

Exports use available fields and retain incomplete-author/missing-field information. Each deployment/account has independent records.


There is currently no catalog-wide paper deletion API or button. Removing a bookmark only changes the current user’s saved flag and preserves the note. Unchecking a source stops collecting it on future saved scopes; already imported papers remain. A future global-removal workflow needs recovery and re-import suppression before it can safely replace this behavior.

## Source state and unified collection scope

Open Sources & collection for a modal with Sources, Scope, Automation and Activity panels. Administrative configuration requires login; continue/resume is under Activity. Channels, job states and fetched/new/updated/unchanged/filtered counts remain available. Every source uses one form: sources, research directions, incremental/backfill mode, dates, candidate page size, page budget and include/exclude terms. There is no platform-specific category-code input; the backend maps the shared directions into native queries.

| Source | Current scope and date semantics |
| --- | --- |
| arXiv | Native categories/terms derived from directions, partitioned paging; update dates for increments and first-submission dates for backfills |
| USENIX OSDI 2025 | Complete official 2025 catalog snapshot with inline abstracts; fixed-edition catalogs are not constrained by a date window |
| ICML 2025 | Complete official PMLR volume 267 catalog snapshot without inline abstracts; fixed-edition catalogs are not constrained by a date window |
| AAAI 2025 | Publisher-deposited Crossref records for 2025; full-year bootstrap followed by metadata-update increments |
| Crossref | Conference/journal metadata with separate direction queries, update/publication date windows and cursors |
| IEEE Xplore | Direction queries, insertion-date increments and publication-year backfills; requires IEEE_XPLORE_API_KEY |
| CVPR 2025 | Official CVF accepted-version finite snapshot; title/authors/PDF, no inline abstracts in the verified directory |
| CoRL 2025 | Official PMLR volume 305 snapshot; event year and actual publication date stay distinct; no inline abstracts in the verified directory |
| ICLR 2025 / NeurIPS 2025 | Public accepted OpenReview topic searches with exact venue IDs, acquired abstracts and update-date filtering; first selected-edition bootstrap, not full-venue enumeration |
| TMLR | Public accepted journal topic searches on OpenReview; true modification dates for incremental windows, pdate retained as acceptance date rather than an exact publication date |

OpenReview search does not reliably honor update ordering, so collection scans all pages of each frozen topic query and filters dates locally. Changing result totals trigger bounded query replay; reaching its 10,000-result window never completes the watermark. The public list endpoint requiring a challenge is not used or bypassed.

Every configured source can be selected or deselected. Direction selection never adds a source. Draft sources/directions remain editable during background work while the active job retains its frozen scope. An empty draft is allowed, but Start/Save requires at least one source and direction. Unconfigured credential-dependent sources stay disabled with a reason.

Refresh saved configuration in the header uses the server's stored scope. Start configured collection uses the lower draft; editing it does not change the schedule. Continue job resumes only the saved job, not the draft. Page/run limits are per-source candidate budgets, so duplicates and filters reduce new-record counts.

## Scheduled increments and publication backfill

Administrator: expand Discover → Sources & collection → Scheduled incremental collection. Enable scheduled collection / Disable scheduled collection takes effect immediately on the saved scope, without saving or validating draft edits. Turning it off lets the current batch finish and stops further automatic batches. To change scope or interval, Load saved configuration, edit the shared form, then Save interval and scope below; saving preserves the switch. Run saved configuration now is independent of that switch. The default interval is 360 minutes, editable 15–10080. Schedules use rolling increments and omit manual historical dates. Closing the browser does not stop execution, but the backend container must run. Budget-paused work resumes after about one minute; completed scopes wait for the configured interval and failures retry after about five minutes. Papers, saves, notes and checkpoints remain available when disabled.

New papers per cycle (all sources) is editable in Automation or Scope; both controls share one draft. Use a whole number from 1 to 10000, or leave it blank for no limit. Saving applies it to later jobs without changing either automatic switch. Only genuinely new canonical papers after cross-source identity resolution consume the allowance, shared by every source and one-minute continuations of the same cycle. Duplicates, updates and filters do not consume it. At the limit, wait for the normal collection interval; the next cycle receives a fresh allowance and carries the frozen range and checkpoints forward. An unfinished page is replayed without prematurely advancing the watermark. Candidate page size/page budgets still bound requests separately. There is no additional daily or weekly total cap.

Publication metadata backfill has an independent Automatic publication verification switch, defaulting off on migration and fresh databases. Neither it nor collection controls the other. Enabling it checks existing preprint conference/journal evidence without importing papers. Previously unchecked records are processed when due in batches of at most 25. Unresolved records, review candidates and query failures use the saved whole-day retry interval: seven days by default, editable from 1 to 365. Reliable links normally retain thirty-day checks. Saving days reschedules pending records from their last check without changing either switch, collection scope or evidence. Immediate toggles neither validate nor save drafts; disabling lets the running batch finish and prevents unstarted automatic callbacks.

Next automatic eligibility accounts for per-paper deadlines and provider cooldowns; execution requires a running backend and available work queue. Manual backfill remains available for due records while automatic checks are off, respecting both retry times and provider cooldowns. Access challenges/denials default to six-hour cooldowns, rate limits respect Retry-After and other failures use bounded backoff. Cooldown expiry does not guarantee provider recovery. Pending totals differ from currently due work, and provider issues can overlap successful links.

Publication inventory and query outcomes are different counts. The mutually exclusive latest-query categories are matched, completed without automatic association, incomplete and not checked. Provider call/failure/cooldown counts are separate diagnostics, not additional papers. Challenge/access/rate/timeout failures have source-level cooldowns across batches. Existing formal native records are matched locally first; old verified evidence survives a failed refresh.

## Research directions and filtering

The public catalog has 14 concrete directions: six computing topics and the eight embodied topics below. Directions match any; manual include/exclude terms remain additional conditions. Legacy aggregate choices expand into the eight concrete directions without discarding existing interests.

| Direction | Example terms |
| --- | --- |
| Vision-language-action | vision-language-action, robot foundation model |
| Manipulation and dexterity | robotic manipulation, dexterous manipulation |
| Navigation and VLN | vision-language-navigation, ObjectNav |
| World models and planning | robot world model; generic terms need robot context |
| Imitation learning and robot RL | imitation learning, diffusion policy with robot context |
| Locomotion and humanoids | humanoid, legged locomotion, quadruped |
| Sim-to-real and robot data | sim-to-real, robot dataset |
| 3D perception and scene understanding | 3D perception, embodied perception |

Rules check titles, acquired abstracts and tags; a paper may match multiple topics. Generic RL/world-model words do not alone establish embodied relevance. Native query capabilities and metadata completeness vary, so a shared form does not promise all related papers or conference editions.

## Acquisition and publication information

An arXiv label identifies acquisition and does not establish acceptance. Explicit source types produce Conference: name or Journal: name in cards/details. Formal publication years remain separate from preprint submission years. Untyped venues retain a neutral publication name rather than a guessed type.

Crossref, DBLP and registered PMLR matches require title/authors or explicit compatible identifiers. Details retain DOI, evidence, matching method and check time. Author-reported, editorial and matched bibliography states keep their distinct evidence explanations. Ambiguous/conflicting candidates require review; unknown is not rejection. Provider failures retain previous evidence and retry on schedule.

An official fallback feed is degraded material, not completed query coverage, and does not advance the original watermark. Failures retain papers, saves and notes. Empty same-version fields do not erase reliable values; replaced versions are archived. A PDF link does not mean full text was downloaded. Strong-compatible cross-source identities merge conservatively with old-ID aliases and full native bibliographies. Conflicting DOI/arXiv identifiers stay separate for review. There is no arbitrary web deletion control; a backed-up development reduction is available through the maintenance CLI.

## Conferences

The directory follows the seventh CCF 2026 edition. Filter conferences/journals by A/B/C rank, research field, deadline status and name. The initial view shows upcoming AI A/B conferences in bounded pages, with A before B and the nearest actionable submission within each rank. All and Unannounced reveal entries without published edition dates. Unknown dates are not extrapolated from earlier years. Directory provenance and counts are in `backend/app/deadlines/data_provenance.json`.

Open a card for the complete timeline: suggested account creation, submission opening, abstract/full-paper deadlines, review-stage/final notifications and meeting dates. Preserve original timezones and precision. Expired submissions are marked; an expired abstract can make a still-open full-paper deadline unavailable to new submissions. Unknown clock times or timezones remain unknown instead of assuming midnight or AoE.

An independent background task checks dates every 24 hours; ordinary browsing reads the local cache. Public CCFDDL data provides broad community-maintained coverage, while an official ICML 2027 Dates/CFP adapter cross-checks complete milestones. Official same-edition evidence takes priority. Parsing conflicts/failures preserve the previous good snapshot; attempts, successes and failures are separate. The application container must remain running; after downtime it checks when due. Successful community synchronization does not mean every conference website has been independently verified.

Related papers lists locally indexed papers with matching publication-venue evidence and pagination. Empty results remain explicit, with bibliography/official links available. Opening the panel does not ingest a complete proceedings. Journals expose their ranking and bibliography; rolling submissions are not represented as annual conference deadlines. Following/reminders, ICS subscriptions and official adapters for every venue remain unimplemented.

Sources: [2026 directory](https://ccf.atom.im/), [official CCF directory](https://www.ccf.org.cn/Academic_Evaluation/By_category/), [CCFDDL](https://github.com/ccfddl/ccf-deadlines), [official ICML dates](https://icml.cc/Conferences/2027/Dates).

## My, language and appearance

My contains interface language, light/dark/system appearance and interests. Original titles/abstracts remain available. Interests can filter Discover through Only my interests. Language, appearance and interests are currently browser-local and do not synchronize to another device with the account.

Saved papers/notes are stored under the server account. Sign out from My after use.

## Common situations

| Situation | Action |
| --- | --- |
| Registration is missing/blocked | Registration is closed; ask the maintainer for a configured account |
| An import has no abstract/analysis | Only obtained material is shown; visit the source. Missing abstracts retain a material status; interactive excerpt analysis is deferred |
| Source refresh fails | Inspect state, retain the existing collection and retry later or contact the maintainer |
| Mobile dock disappears | Scroll upward or return to the top; this is the shared scroll policy |
| Interests differ across devices | Interests are browser-local; saved papers/notes are account records |
| Data seems missing after restart | Developers should check the Compose project, data volume and DB path in the development guide |

Continuous acquisition, recommendation and paper analysis follow the [technical plan](technical-plan.md) and progress. A UI entry does not establish completion of the corresponding planned service.

## Automatic technical reading

The existing motivation, problem evidence, method and evaluation sections show one cached API-generated bilingual reading. Each section is continuous prose with natural paragraphs; no numbered claim cards or per-claim separators appear. Related original text is collapsed once per section. Available references open the actual acquired text/page; a missing reference does not itself hide the generated explanation.

Analysis uses complete acquired public HTML/PDF body text first. If retrieval or reliable parsing fails, it uses a complete stored abstract and retains the fallback reason in backend metadata. Missing or excerpt-only abstracts cannot stand in for a complete paper. Model failure does not replace an available body with the abstract. PDF extraction covers text, not guaranteed visual understanding of figures or tables.

Chinese is the default. Change Interface language in My to read the already stored English version; original titles, abstracts and quotations retain their original language. Opening detail, refresh, reopening and language changes only read the cache, never submit model requests. Pending/failed jobs show progress and a safe reason rather than invented results. The reading view omits the material-scope and AI-generation notices and the repeated abstract/source buttons beneath sections. Use the Abstract & sources tab for the abstract; body-source links and related passages remain available. There is no separate select/paste/generate form in this round.

The default narrative workflow calls the model once for both languages, guided by a system instruction about coherent writing, source faithfulness, experimental conditions and format. Basic JSON/required-field checks protect display and storage. The stored AI-generated provenance does not mean strict factual verification. Unknown source IDs are discarded; no per-number or comparison-word gate blocks otherwise displayable prose.

Server settings separately control the model connection, daily actual-call allowance and catalog automation; see [development](development.md#ana-01-model-configuration). A normal new narrative job uses one request. Failed or interrupted requests are retained and not automatically repeated. Streaming and a 900-second wait remain available; blank output limits omit application token caps. Provider limits still apply. Development currently leaves catalog analysis off, and this code revision adds no paid model request.

Existing successful bilingual readings remain available for the same acquired material, including earlier explicitly source-corrected and cross-model reviewed examples. Their original status/history is retained. Legacy failures are not converted into successful narrative results or retried by browsing. The 205-paper authorized development subset, private notes/bookmarks and billing audits remain; historical acceptance details live in [progress](progress.md).
