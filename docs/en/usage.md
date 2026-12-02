# User guide

[中文](../zh-CN/usage.md) | [English](../en/usage.md)

This page covers current operations. See [development](development.md) for startup and [progress](progress.md) for remaining work. Open the site supplied by its maintainer, or start locally and visit `http://127.0.0.1:5173`.

## Account and navigation

Guests can browse, search, open papers and view conference dates. Saving, private notes and citation export require login. Only the configured administrator account is available; registration is closed. The deployment maintainer shares credentials separately.

Desktop navigation and the mobile dock contain Discover, Saved, Conferences and My. On mobile, downward scrolling hides the dock; upward scrolling or returning to the top restores it, including inside paper dialogs. Tab navigation also reveals it.

## Discovery and filters

1. Browse cards in Discover and select a topic.
2. Switch between curated and latest order. Mobile sorting uses a sliders icon; topics scroll horizontally.
3. Open a title/cover for detail or use the bookmark icon to save.

Curated/topic/date order uses basic rules; no personalized recommendation model is integrated. A fresh instance contains 14 examples, and refreshes can change the collection. Covers are application schematics; source figures are not integrated yet.

## Search

Submit a title, author, arXiv ID or keywords in the top search box. Search covers the indexed local collection and requires every query term to match. If empty, shorten the query or check that the paper was imported. DOI lookup, semantic retrieval and broad online search remain unimplemented.

## Paper detail

| Area | Use |
| --- | --- |
| Technical reading | Inspect motivation, problem evidence, method and validation; check material scope/status first |
| Abstract and source | Compare the original abstract/excerpt and open its source; records without an abstract remain bibliographic |
| My notes | Sign in, edit/save your understanding and refresh to confirm persistence |
| Original/PDF | Open source material; selected reviewed examples also have version-specific PDF page links |
| Experiment conditions | Display models, hardware, workloads and metrics only when supported, with source links |

Existing reading content includes curated examples. The PagedAttention card covers selected v1 sections with four locators, rather than a completed analysis of every paper. Imports can be marked awaiting analysis; there is no automatic LLM analysis service yet.

## Saving, notes and export

- Sign in and use the bookmark to save or unsave a paper.
- Saved shows all saved papers or those with notes. Open an entry to continue reading.
- In My notes, edit and save. Saving a note also saves the paper; notes are private to that account.
- Download BibTeX from detail/Saved. The backend export API also supports RIS. One-click Zotero synchronization is not implemented; files support manual import, whose actual compatibility example still needs verification.

Exports use available fields and retain incomplete-author/missing-field information. Each deployment/account has independent records.

## Source state and administrator refresh

Expand Sources to inspect indexed counts, initial/imported records, acquisition channels and recent results. An administrator can refresh and inspect running/completed/failed outcomes.

Only the official arXiv query plus `cs.DC` Atom fallback and the OSDI 2025 official list are registered, up to 12 records each per refresh. Recent completed work is reused; failures retain existing papers and can be retried. These are bounded integration checks; continuous ingestion, broader coverage and paper screening remain work items.

## Conferences

Conferences shows selected locations, dates and submission events. Tracks, abstracts, full papers and notifications are separate. Open a date/source link to verify official information.

Times retain the conference's original zone. Date-only events do not invent a clock time, and unknown dates are marked. A full-paper deadline may remain open after abstract registration closes; check eligibility notes as well. This is a checked manual snapshot, without automatic updates, following or ICS subscriptions.

## My, language and appearance

My contains interface language, light/dark/system appearance and interests. Original titles/abstracts remain available. Interests can filter Discover through Only my interests. Language, appearance and interests are currently browser-local and do not synchronize to another device with the account.

Saved papers/notes are stored under the server account. Sign out from My after use.

## Common situations

| Situation | Action |
| --- | --- |
| Registration is missing/blocked | Registration is closed; ask the maintainer for a configured account |
| An import has no abstract/analysis | Only obtained material is shown; visit the source. The analysis pipeline remains pending |
| Source refresh fails | Inspect state, retain the existing collection and retry later or contact the maintainer |
| Mobile dock disappears | Scroll upward or return to the top; this is the shared scroll policy |
| Interests differ across devices | Interests are browser-local; saved papers/notes are account records |
| Data seems missing after restart | Developers should check the Compose project, data volume and DB path in the development guide |

Continuous acquisition, recommendation and paper analysis follow the [technical plan](technical-plan.md) and progress. A UI entry does not establish completion of the corresponding planned service.
