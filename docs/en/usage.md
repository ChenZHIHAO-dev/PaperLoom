# User guide

[中文](../zh-CN/usage.md) | [English](../en/usage.md)

This page covers current operations. See [development](development.md) for startup and [progress](progress.md) for remaining work. Open the site supplied by its maintainer, or start locally and visit `http://127.0.0.1:5173`.

## Publish and read paper cards

1. Choose **Sign in** or **Create account**. Once signed in, select **＋ Publish** in the top bar or start with a paper in **Candidates**. The upgrade leaves Featured empty and retains catalog entries, bookmarks, notes and conference navigation.
2. **Only a title and body are required.** Write Markdown directly in Vditor or choose **Insert template**. Switch between instant rendering and split preview with KaTeX, tables and code. The collapsible metadata section accepts an optional English title, venue, year, URL and up to five tags.
3. Choose **Upload .md** or drop a UTF-8 file up to 1 MiB. Select one entry for multiple headings like `## S1 · English title`. The complete note enters the editor and recognized metadata fills the corresponding fields. Remove private information before publishing. Click, drag or paste up to five PNG, JPEG or WebP figures (5 MiB each). Drag or use arrows to move the cover to the first position. No figures means a typographic cover. Embedded remote images do not load.
4. Optional **AI draft** uses the saved personal model. Check the outgoing note or supply an arXiv or OpenReview URL with notes blank. **Confirm generation** spends one request and replaces the body with three editable Chinese sections. Verify reported results, especially with abstract-only material. Browsing, importing, saving and publishing do not invoke the model.
5. **Save draft** keeps work private. **Publish** makes the text and figures public. Share only material suitable for publication. Authors can edit, withdraw to draft or archive. Personal deployments can disable signup with `REGISTRATION_OPEN=false`. Existing signed-in accounts can still publish.
6. Save 1–20 shortcuts in My. Open a card to read. On mobile, switch papers with buttons or swipe at a scroll boundary. Sign in to bookmark, export BibTeX or ask follow-up questions. Suggested questions prefill the composer and wait for explicit sending.

## Account and navigation

Guests can browse, search, open papers and view conference dates. Saving, private notes, citation export, AI chat and personal model/task management require login. Open **My → Sign in → Create account**, enter a username and password, and confirm the password. Successful registration signs you in as a reader. Usernames take 3–32 ASCII letters, digits, underscores or hyphens and start with a letter or digit. Passwords take 8–128 characters. The configured administrator continues to manage collection. Each reader has private records, model settings and tasks.

Desktop navigation and the mobile dock contain Discover, Library, Conferences, AI chat and My. On mobile, downward scrolling hides the dock; upward scrolling or returning to the top restores it, including inside paper dialogs. Tab navigation also reveals it.

## Catalog and filters

1. In Discover, open Catalog. Use Filters to combine topics and advanced conditions.
2. Choose catalog or latest order. Mobile sorting uses a sliders icon; topics scroll horizontally. Catalog order preserves local insertion order and does not imply citation or personalized ranking.
3. Apply the filter draft to update the result summary. Reset clears only the draft until Apply; Clear filters removes the applied conditions. Closing the dialog leaves the current results unchanged.
4. Lists show 50 records per page with navigation above/below results. All conditions are applied before pagination and totals cover the full matching collection. Filter/sort/interest changes return to page one; bookmarks and source refreshes retain or clamp the current page.

| Filter | Matching rule |
| --- | --- |
| Research topics | Match any selected topic by default; Match all selected topics requires every chosen direction. No selection leaves topics unrestricted. Only my interests uses the existing saved interests without changing them. |
| Conference/journal | Filter the recorded publication type, including unknown/unverified, and optionally select venue names. Multiple names match any, while type and names must both hold. |
| Publication year | Use an inclusive start/end range of recorded formal publication years. Preprint first-submission years are not substituted. Leave both bounds blank to retain papers with unknown years. |
| Citations | Enable a configurable minimum recorded count. Missing counts remain unknown and do not match the minimum, including a minimum of zero. |
| Best Paper / Oral | Match any selected recognition from explicit recorded award/presentation fields. These selections intersect the citation, topic and publication conditions. Titles, abstracts, tags and private notes do not establish awards. |

Option counts describe the whole indexed collection, rather than changing with each other filter. Coverage notes show how many papers have recorded publication years, citations or recognition; missing metadata can therefore produce an honest empty result. The filter does not query external services to fill those fields. Cards show recorded citation counts or recognition only when available. A fresh instance contains 14 examples; covers are application schematics, not extracted source figures.

## Search

Search checks published card titles, venues, years, tags and Markdown text. Choose Search all papers to search the catalog.

Submit a title, author, arXiv ID or keywords in the top search box. Search reads local titles, abstracts, curated summaries, authors and tags; every whitespace-separated term must match literally, ignoring case. Choose All indexed fields or Title only. Results include the actual matched field and a bounded excerpt with highlighted terms, plus paginated totals. A FlashAttention hit may be a baseline comparison, verification target or implementation mention; matching alone does not establish that the paper adopted the method. Generic attention text does not match the compound term FlashAttention. Full-text relation extraction, DOI lookup, semantic retrieval and broad online search remain unimplemented.

## Paper detail

The paper identity and close button remain fixed at the top while the body scrolls. Select **Open reader** to read within PaperLoom. Your uploaded PDFs also open directly from Library.

| Area | Use |
| --- | --- |
| Technical reading | Inspect motivation, problem evidence, method and validation, with related original passages |
| Abstract and source | Compare the original abstract/excerpt and open its source; records without an abstract remain bibliographic |
| My notes | Sign in, edit/save your understanding and refresh to confirm persistence |
| Original/PDF | Open source material; selected reviewed examples also have version-specific PDF page links |
| Experiment conditions | Display models, hardware, workloads and metrics only when supported, with source links |

Existing reading content includes curated examples. The PagedAttention card covers selected v1 sections with four locators, rather than a completed analysis of every paper. Imports can be marked awaiting analysis; the four Technical review fields display background full-text-first analysis with complete-abstract fallback. Curated records remain stored and are not presented as model output.

### In-app reader

- Use the toolbar to jump to a page, zoom, find text or open thumbnails. Collapse the tools panel to make space for the original. Cloud records open an available PDF first, followed by HTML full text. Abstracts and excerpts show their actual coverage and link to the source page.
- Sign in to save your position and notes automatically. Select text in a PDF or HTML body to highlight, annotate or insert a passage into the chat input. Locate an annotation or mark the paper as read under My notes.
- Open **Translation** to keep the original and matching translation visible together. The right panel contains collapsible Selection translation and Page/Paragraph translation sections. Selecting text and choosing Translate opens the selection section, where the user can choose the target language and translate. Translate the current unit or confirm translation of remaining readable full text. Abstracts and excerpts use the actual displayed scope. Paragraphs have first-line indentation, equations are separated and centered, and a copied PDF formula with a reliable match is displayed using its exact original glyphs. Each new request shares the personal daily allowance. Saved translations are bound to the original version and language. Scrolling, folding sections and reopening use the saved results. Scanned pages without extractable text are marked unavailable, and very long materials can be translated one unit at a time.
- Open Technical review or AI chat to work with the current paper. Confirm a new review or send a question to use your personal model and allowance. Analysis of uploaded papers requires extractable PDF text.
- Select Link a local PDF to choose or upload an original for a cloud paper. Reopening that version under the same account restores its saved position.

## Personal library and export

- In **Library**, upload PDFs from your computer and view them alongside saved cloud papers. Each file can be up to 20 MiB. Uploaded originals are stored under your server account and available after sign-in on another device.
- Library only shows your uploads and saved cloud papers. Filter by source, notes or keywords. Browse the public catalog in **Discover** and save a paper to add it to your library.
- On an uploaded PDF, you can edit its title and note, download the original or delete it from your library. Uploading the identical file again brings up the existing record and preserves its edits.
- BibTeX and RIS exports use saved cloud bibliographies. Cloud notes and PDF records are private to their respective accounts. The shared collection schedule is managed by the deployment administrator.

## Source state and unified collection scope

Open the outlined Sources & collection action beside Filters for a compact dialog with Sources, Scope, Automation and Activity panels. Administrative configuration requires login; continue/resume is under Activity. Field labels, validation errors, job counts and current cooldowns remain visible; provider diagnostics are expandable. Every source uses one form for sources, research directions, incremental/backfill mode, dates, Maximum candidates per run and include/exclude terms. There is no platform-specific category-code input; the backend maps shared directions into native queries.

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

Refresh saved configuration in the header uses the server's stored scope. Start configured collection uses the lower draft; editing it does not change the schedule. Continue job resumes its frozen scope and checkpoints, not the draft. Existing jobs keep their original paging rules; saved schedules are not silently migrated. Starting a new collection or saving the draft submits the new global candidate allowance.

Maximum candidates per run defaults to 150 and accepts a whole number from 1 to 2000. It is shared across all selected sources for each run or resume: duplicate, filtered and invalid raw candidates all consume it, so it is not a target number of new papers. Sources advance in page turns. If the remaining allowance cannot fit a frozen native page, such as a Crossref cursor page, the run may stop below the cap; records are not truncated past the cursor. Continuing an eligible job receives a fresh candidate allowance while retaining its cumulative counters and checkpoints, so a job's total fetched count can exceed one run's limit.

## Scheduled increments and publication backfill

Administrator: expand Discover → Sources & collection → Scheduled incremental collection. Enable scheduled collection / Disable scheduled collection takes effect immediately on the saved scope, without saving or validating draft edits. Turning it off lets the current batch finish and stops further automatic batches. To change scope or interval, Load saved configuration, edit the shared form, then Save interval and scope below; saving preserves the switch. Run saved configuration now is independent of that switch. The default interval is 360 minutes, editable 15–10080. Schedules use rolling increments and omit manual historical dates. Closing the browser does not stop execution, but the backend container must run. Budget-paused work resumes after about one minute; completed scopes wait for the configured interval and failures retry after about five minutes. Papers, saves, notes and checkpoints remain available when disabled.

New papers per cycle (all sources) is editable in Automation or Scope; both controls share one draft. Use a whole number from 1 to 10000, or leave it blank for no limit. Saving applies it to later jobs without changing either automatic switch. Only genuinely new canonical papers after cross-source identity resolution consume this separate allowance, shared by every source and one-minute continuations of the same cycle. Duplicates, updates and filters do not consume it. At the limit, wait for the normal collection interval; the next cycle receives a fresh new-paper allowance and carries the frozen range and checkpoints forward. An unfinished page is replayed without prematurely advancing the watermark. The global raw-candidate limit applies independently on every run/resume. There is no additional daily or weekly total cap.

Publication metadata backfill has an independent Automatic publication verification switch, defaulting off on migration and fresh databases. Neither it nor collection controls the other. Enabling it checks existing preprint conference/journal evidence without importing papers. Previously unchecked records are processed when due in batches of at most 25. Unresolved records, review candidates and query failures use the saved whole-day retry interval: seven days by default, editable from 1 to 365. Reliable links normally retain thirty-day checks. Saving days reschedules pending records from their last check without changing either switch, collection scope or evidence. Immediate toggles neither validate nor save drafts; disabling lets the running batch finish and prevents unstarted automatic callbacks.

Next automatic eligibility accounts for per-paper deadlines and provider cooldowns; execution requires a running backend and available work queue. Manual backfill remains available for due records while automatic checks are off, respecting both retry times and provider cooldowns. Access challenges/denials default to six-hour cooldowns, rate limits respect Retry-After and other failures use bounded backoff. Cooldown expiry does not guarantee provider recovery. Pending totals differ from currently due work, and provider issues can overlap successful links.

Publication inventory and query outcomes are different counts. The mutually exclusive latest-query categories are matched, completed without automatic association, incomplete and not checked. Provider call/failure/cooldown counts are separate diagnostics, not additional papers. Challenge/access/rate/timeout failures have source-level cooldowns across batches. Existing formal native records are matched locally first; old verified evidence survives a failed refresh.

## Research directions and filtering

The public catalog has 14 concrete directions: six computing topics and the eight embodied topics below. Collection directions match any; manual include/exclude terms remain additional conditions. Discovery independently supports any/all direction matching. Legacy aggregate choices expand into the eight concrete directions without discarding existing interests.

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

Four views separate CCF conferences, Architecture & AI Infra, Followed venues and journals. The seventh CCF 2026 directory retains 386 conference and 295 journal recommendation rows, with MLSys as an additional unranked venue. Directory ranks/official fields and editorial research tags are separate attributes.

On mobile, advanced controls sit under Filters and order. The desktop table includes meeting dates/location, stars and calendar actions. An empty Following view links to CCF conferences or Architecture & AI Infra. If all selected venues lack announced dates, export shows feedback without producing an invalid file.

Architecture & AI Infra provides seven optional tags: architecture, systems/scheduling, AI Infra, AI conferences, networking, EDA/FPGA and HPC/storage. Multiple tags match any selected direction. Directory views filter field, rank and name. Conference ordering supports next submission, CCF rank and meeting dates, with 30/90/180-day windows. Filtering, followed-venue priority and sorting happen before server pagination. Full-paper deadlines that require an existing abstract are marked separately.

Switch between cards and a desktop comparison table; the device remembers the view, with cards preferred on narrow screens. Five-stage indicators use actual known abstract, paper, rebuttal, notification and meeting dates; missing stages remain unknown. Details retain original timezone, precision and sources, with local clock conversion only for exact instants. Edition/track groups separate rounds and allow historical rounds to fold. Suggested account creation is distinct from paper submission.

Use the star on cards, table rows or the fixed detail header to follow a venue. Followed IDs belong to this device rather than an account's cloud paper library. When browser storage is unavailable, the current page remains usable. Download one venue or merge followed venues into `.ics`. Exact instants export in UTC; date-only nodes become all-day markers with original-zone explanations. Files are snapshots and need downloading again after changes; automatic subscription and message reminders remain pending.

Background checks run every 24 hours; page reads use the local cache. CCFDDL supplies broad community coverage; ICML, ICLR and MLSys 2027 have independent official adapters. MLSys reads its new first-party public date/edition API rather than stale search snippets. Each provider keeps its last good snapshot and check times; same-edition official evidence wins and conflicts remain visible. All-TBD placeholders do not displace useful editions. Unambiguous community meeting ranges become structured dates, while uncertain strings stay verbatim.

Related papers lists indexed papers across editions with matching publication evidence, plus DBLP/official links. Opening it does not collect complete proceedings. Journals expose classifications and bibliography; special-issue/round deadlines follow journal notices. Missing dates are never projected from prior years.

Sources: [2026 directory](https://ccf.atom.im/), [official CCF guidance](https://www.ccf.org.cn/Academic_Evaluation/By_category/), [CCFDDL](https://github.com/ccfddl/ccf-deadlines), [ICML dates](https://icml.cc/Conferences/2027/Dates), [ICLR dates](https://iclr.cc/Conferences/2027/Dates), [MLSys dates](https://mlsys.org/2027/dates).

## My, language and appearance

My contains interface language, light/dark/system appearance and interests. Original titles/abstracts remain available. Interests can filter Discover through Only my interests. Language, appearance and interests are currently browser-local and do not synchronize to another device with the account.

Saved papers/notes are stored under the server account. Sign out from My after use.

## Common situations

| Situation | Action |
| --- | --- |
| Registration is unavailable | The deployment owner can enable new accounts with `REGISTRATION_OPEN=true`. Existing accounts can still sign in when registration is closed. |
| An import has no abstract/analysis | Only obtained material is shown; visit the source. Missing abstracts retain a material status; interactive excerpt analysis is deferred |
| Source refresh fails | Inspect state, retain the existing collection and retry later or contact the maintainer |
| Mobile dock disappears | Scroll upward or return to the top; this is the shared scroll policy |
| Interests differ across devices | Interests are browser-local; saved papers/notes are account records |
| Data seems missing after restart | Developers should check the Compose project, data volume and DB path in the development guide |

Continuous acquisition, recommendation and paper analysis follow the [technical plan](technical-plan.md) and progress. A UI entry does not establish completion of the corresponding planned service.

## Technical readings for catalog papers

The existing motivation, problem evidence, method and evaluation sections show a cached bilingual API reading. Each section uses continuous prose and natural paragraphs, with one collapsed related-source area. Known references open actual acquired text/pages; missing references do not hide otherwise valid generated prose.

Analysis uses complete acquired public HTML/PDF body text first. Only retrieval or reliable parsing failure permits a complete stored abstract fallback, with actual scope/reason metadata. Missing/excerpt-only abstracts cannot replace complete material; model failure cannot replace an available body. The same plus also accepts PDF, UTF-8 TXT/Markdown and DOCX: four documents per turn, 10 MiB and 200,000 extracted characters each. Preview/remove or send a document without a question. Complete extracted text persists privately with its turn and is included in later history; limits fail explicitly without truncation. Unreadable, encrypted or text-empty documents fail rather than claiming OCR. Upload and preview never call a model. Enter sends, Shift+Enter starts a new line; there is no visible count or shortcut instruction. After an unknown send, click the retry arrow explicitly; Enter does not retry it.

Automatically read paper figures defaults on and adds available page images to the same reading request. The result shows its actual saved images, pages, omissions and failures. Enabling it neither regenerates old text results nor marks them as image-based. Supplying images does not establish correct understanding of every figure.

Chinese is the default; changing interface language selects stored English without translating the original title, abstract or quotations. Reading, refresh, reopening and language changes do not submit generation or translation jobs. Signed-in readers prefer their own successful reading and keep that previous success while a new task is pending; guests continue to read existing shared results. Personal results are not added to the anonymous shared cache. Progress and fixed safe failure reasons remain visible; the material-scope/AI disclaimer and repeated per-section abstract buttons stay removed. The Abstract & sources tab and original-source links remain available.

The default narrative workflow generates both languages in one request. System instructions constrain coherent writing, source faithfulness, experimental conditions and format; the backend requires complete JSON and four nonempty bilingual fields. Unknown optional source IDs are dropped privately. There is no mandatory second review or per-number/comparison gate. The stored AI-generated status does not mean strict factual verification.

Use My → Paper analysis and tasks for personal configuration and operations below. Normal generation uses one actual model request; failed, interrupted and historical attempts remain recorded without automatic retry. Existing shared successes and old failure/billing history are preserved. The narrative workflow has a saved real-API full-text success with all four Chinese/English fields populated. That example does not establish quality across papers or fields; broader content sampling remains follow-up. This image increment makes zero paid calls; current model/proxy visual compatibility and output quality remain untested live.

## AI chat

Sign in and open AI chat for a private, multi-turn text/image/document conversation. It uses your saved model profile in My → Paper analysis and tasks, including the API key, thinking, streaming, timeout, output cap and model proxy. There is no separate chat key or environment configuration. Chat and paper analysis share your UTC daily request allowance; Usage can show chat separately. Chat requests do not add to today's successfully analyzed-paper count.

1. Start a new conversation and enter a question directly, or select one indexed paper before the first send. A conversation's paper cannot be changed later; start another conversation to change context. Creating or opening a conversation does not retrieve material or call the model.
2. Send authorizes one model request without a second confirmation. For a selected paper, the first send prepares and freezes complete acquired body text; only body retrieval/parsing failure allows a complete-abstract fallback. The actual range, source and fallback state remain in saved material metadata. Later turns reuse the same material and conversation history without silently truncating them. Provider context limits can still cause a visible failure.
3. Read the response as text arrives when provider streaming is enabled. Your messages and responses persist privately on the server. Reopen the conversation to read its saved state; refresh, history selection and interface-language changes do not submit requests. Closing the page does not cancel running work. New replies follow the language selected when sent; existing messages are not automatically translated.
4. Cancel only queued/preparing work before dispatch. A running call cannot be cancelled. Failed/interrupted turns are not retried automatically. After an unknown network outcome, Retry send reuses the original submission identity, text, image and document selection to avoid a duplicate request.
5. Rename beside the title, including during generation. Saves check the title revision; conflicts retain the draft until an explicit reload. Default short names combine paper name and first question, using Paper discussion when empty, without a naming model call. Confirm deletion only when inactive; it clears messages/context and image references while retaining request/token metadata for accounting.

Use the plus inside the input or paste an image from the clipboard into the question field to add static PNG, JPEG or WebP files, at most four per turn and 8 MiB per raw file. Preview, enlarge or remove them, or send images without text. Uploading only stores data and uses no model request or request allowance; Send explicitly authorizes a model request. Failures preserve question/images. Saved images can reopen, and later requests include complete text-and-image history without silent truncation. Logout/account changes abort uploads and clear private files, URLs and drafts.

Automatically read paper figures defaults on and is captured for new work. Chat and four-section readings can include available whole-PDF-page images, at most eight per paper. The compact header omits context-image prose; each answer retains its own actual image manifest. Adopted conversation page images are not silently removed when the option is later disabled. Expand coverage for actual pages, omissions and failures. Legacy text is neither relabeled as image-based nor regenerated automatically. Image-preparation failure retains available body text instead of substituting an abstract.

Each normalized image is at most 2 MiB. Complete-history requests allow 24 images/16 MiB binary image data, plus a separate 32 MiB JSON bound; excess fails explicitly. A model image rejection fails the request without a text-only resend. Choose an image-capable model, or disable automatic figures and remove uploads before explicitly sending a new request. Direct uploads are independent of automatic figures.

Full-text acquisition is not limited to arXiv: KPerfIR's official USENIX PDF was acquired with all 17 text pages and eight selected page images in a model-free check. Existing conversations keep their frozen text. Start a new paper conversation to use the newly acquired body; old answers and readings are not regenerated or relabeled as image-based.

Chat uses source-aware free-text instructions, not four-section bilingual JSON or strict factual review. Web search, multi-paper retrieval and stronger evidence-grounded Q&A remain unfinished. Material paths are not limited to arXiv, but source integration does not guarantee a body or images for every paper; see [progress](progress.md) for actual acceptance. This increment makes zero paid calls; current model/proxy image compatibility and answer quality remain untested live.

## Personal API settings and tasks

Open My → Paper analysis and tasks for tasks, model settings and usage. Each signed-in account manages its connection, allowance and private results.

1. In Model configuration, save the Chat Completions base URL, model and API key, plus daily request allowance, thinking, streaming, wait time and optional output-token cap. Leave the output cap blank to omit the application cap; provider limits still apply. A blank key keeps the current key; explicitly clear it to remove it. Saved keys are not returned to the browser—only a configured/not-configured state is shown. New accounts start without a key, including additional administrators.
2. Automatic paper figures default on for compatible models. Direct uploads are independent. Saving SQLite settings does not regenerate old results. Refresh before resolving conflicts with another tab.
3. Collection and verification run independently. Neither those schedules nor old automation settings create batch readings. Confirmed single-paper work can be cancelled before dispatch.
4. In Tasks, search an indexed paper and create an individual analysis, or inspect a task and select Regenerate. A preview states the target, input scope, planned request count and remaining allowance. It does not download material or call the model. Confirm the current preview within ten minutes; changed configuration/material/task state requires a fresh preview. Repeating the same confirmation reuses its task. Regeneration creates a new recorded attempt while preserving the old task, result and spending.
5. Cancel pending applies to queued, allowance-waiting or material-preparation tasks before their model request starts. Running model calls cannot be cancelled here. Cancellation retains history and existing results; it does not undo already sent usage. Closing the browser or signing out does not cancel confirmed background work.
6. Filter the task list by type, status, title/ID and UTC creation-date range; open details for progress, safe failure reasons, available result and request/token records. Other users' excerpts, keys, model responses and reasoning are not exposed. The old excerpt/paste analysis panel remains deferred.

The daily allowance uses UTC days and resets at 00:00 UTC, or 08:00 Beijing time. The overview shows the daily limit, remaining allowance and today’s distinct successful papers; detailed request reservations, in-flight work and token counts are available in Usage. Increasing the allowance does not replay failures. Usage supports UTC date ranges and model/day totals for the selected request type, including AI chat and reader translation. Translation shares the same allowance and does not increase the analyzed-paper metric. Actual calls and their recorded usage are counted once; cached results and ledgers are not added again, and reused no-network seeds are excluded. Missing provider usage remains unknown rather than zero. Token totals are not monetary charges; the provider's bill determines the actual cost.

The backend checks confirmed jobs about every twenty seconds. Dispatch depends on queue length and remaining allowance.

### Analysis overview and dialogs

The overview shows the daily allowance, requests left and unique papers successfully analyzed today (UTC). Card drafts consume requests without increasing the analyzed-paper count.

Tasks, Model configuration and Usage open separate dialogs. Task groups separate active, successful, failed and other terminal records. Close a dialog without cancelling background work. Related changes arrive through an authenticated event stream: only affected visible information reloads, and there is no fixed five-second refresh. Opening a dialog, changing a filter or completing an explicit operation loads the relevant information. Configuration drafts and the previous successful reading are retained; none of these reads calls a model.

## Chat reply presentation

AI replies now render headings, emphasis, lists, quotations, tables, code and `$...$` / `$$...$$` mathematics. Existing saved replies use the same renderer without regeneration. Copy answer retains the original Markdown; wide tables, code and equations scroll inside the message.

Chinese top-level answer paragraphs indent by two characters; headings, lists, quotes, tables and English do not. Short inline equations retain native KaTeX layout without a scrollbar or extra focus stop. Only equations wider than their container by over two pixels acquire local scrolling; font readiness and container changes remeasure overflow. Text/copy/persistence remain unchanged.

The inline paper-chat citation locator and its evidence dialog/API have been withdrawn. Existing answers, complete frozen materials, images and charges are retained; historical locator links are no longer interactive. Technical reading keeps its existing Related source passages and renders recognized LaTeX formulas in quotations/full material blocks without changing saved text. Chat keeps a compact paper title, omits material/source/legacy-image and upload-format guidance, uses embedded plus/arrow controls without count/help text and gives more space to answers. Title, model, remaining allowance and actions share a compact toolbar above the conversation. The button at the top of the left sidebar hides/restores desktop navigation; a narrow rail retains the restore button when collapsed. Only a device boolean is remembered; mobile bottom navigation is unchanged.

### Planning and sharing

Desktop Timeline compares venues on the current page across twelve calendar months starting this month. Its axis uses reported calendar dates, not normalized instants. Shapes identify abstract, paper, rebuttal, decision and meeting stages; nearby marks use separate lanes. Venue names and marks open details. Mobile falls back to cards.

New submissions only retains venues with a remaining first-submission action; Official dates only selects current official-source date records. Both apply before pagination. The Architecture & AI Infra coverage counts the complete view scope, independently of further filters or page changes.

Display zones include browser local, Beijing, AoE, UTC and DST-aware PT. Only exact UTC milestones are converted. Date-only nodes and their remaining-day calculations keep source-zone semantics.

Copy this view link shares filters and display choices. Details use a stable venue ID; refresh and browser Back/Forward restore the view. Example: `/?view=deadlines&ddl_view=systems&ddl_tags=arch,ai_infra&ddl_mode=timeline&ddl_tz=UTC&venue=isca`. The application owns `view=deadlines`; the module owns `ddl_*`. Following still uses the recipient device, without serializing private followed IDs in links.

### Source synchronization and date display

The header chip opens per-source states for community, official_icml, official_mlsys and official_iclr, with attempt/success times and sanitized error categories. Global and provider times are separate. Missing history is not inferred as a failure. Reload list reads cached records; administrators can synchronize sources: 202 is queued, 409 means an existing task and 429 requires waiting.

Cards prioritize abstract/paper submissions and show OpenReview account advice below. Mini timelines use the same edition/round, with all other rounds preserved in details. Precise source times are followed immediately by selected-zone conversions. Date-only nodes retain unknown clocks and count source-zone calendar days. Calendar download stays in the fixed detail header; source checks are grouped per round.

## Quick reading and folders

Switch from filtered discovery results to quick reading. Use previous/next controls or arrow keys. Scroll long abstracts to an edge and swipe again to change papers. Without a saved review, read the original abstract or excerpt and expand highlighted sentences for context. Sign in and preview materials and planned requests before confirming a review. Guide questions only fill a draft until sent.

Use the DeepSeek preset for an unconfigured text-only profile, enter a personal API key and save. Review outgoing material before confirming.

Each cloud bookmark or personal paper may have one folder. Parents include descendants. Rename folders or remove empty ones. Limits are 500 folders per account and eight levels. Moving a record does not copy the PDF. Bookmark exports still cover all cloud bookmarks.

## Conference changes

Expand a venue's date history for changes between successful checks with matching source, edition, round, stage, precision and timezone. The first observation establishes a baseline. Up to 12 changes per venue are retained, with a list indicator for detections in the last 14 days. Detection may follow the announcement.
