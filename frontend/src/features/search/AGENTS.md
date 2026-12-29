# Search UI

- Own query results and search-specific layout/state. Keep the submitted query in the URL.
- Distinguish an empty result from an unavailable API. Search the public Papers catalogue at ?view=library&q=... independently of Discover post search. Use the same source-paper composer target as the catalogue.
- Handle missing localized titles and author metadata without inventing replacements.
- Paginate all matching records with the server total and explicit offsets. Reset to page one when the query or search scope changes; preserve the current page for bookmark/note refreshes. Ignore stale responses and clamp a page that is no longer available.
- Search scopes cover indexed metadata or titles only, never imply full-text indexing. Display literal match fields and raw excerpts with safe React text highlights; a mention does not establish method adoption. Keep acquisition source separate from publication evidence.
- Use `ui-ux-pro-max` and `playwright` for affected layout and query-flow checks.
