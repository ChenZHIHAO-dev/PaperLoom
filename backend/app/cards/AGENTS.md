# Editorial paper cards

- Catalog rows are candidates. Never copy draft text or images into papers, automatic analysis, or global search. New cards remain private unless the owner explicitly publishes.
- Only the session owner can edit, archive or view private cards. Recheck visibility on each image request. Keep at most five uploads, normalize with the vision pipeline and validate the exact image_order permutation before writing.
- Publish with a title and a single Markdown body. Legacy sections remain readable. Tags (0–5), source, venue and year are optional. Never emit placeholders for missing metadata.
- Link existing papers by canonical ID without changing their metadata or private records. Standalone cards use card IDs for bookmarks and export. Do not invent missing authors or publication evidence.
- Verify lifecycle, upload rejection, cross-account isolation and legacy data compatibility. Generation is a single user action, never an ingestion or list-read side effect. Summary and formatting return editable Markdown only, with the same per-user quota and duplicate protection as drafting.
- Sort before pagination, including rowid as a tie-breaker. Canonical paper lookup under scope=mine must filter by session owner for every publication status.
