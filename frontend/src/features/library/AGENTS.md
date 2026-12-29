# Personal library UI

- Own the combined, paginated collection of local uploads and saved cloud papers. This private collection lives in My space → Saved. The public Papers catalogue lives in the discover module. Use the shared confirmation dialog for destructive actions. Local titles and notes use an owner-scoped dialog, while cloud records retain the standard paper-detail flow. Private data and export links require a session.
- Preserve notes and saved state when switching views, and clear private results after logout/account changes.
- Expose the dedicated reader for owned uploads alongside the existing metadata editor and PDF download.
- Use `ui-ux-pro-max` for layout changes and `playwright` to verify save/unsave, export, failure and identity transitions.
- Load the server's owner-scoped folder tree with the collection. Include the expected owner header when editing folders. Distinguish unfiling from removing a bookmark or deleting a PDF. Parent filters include descendants, and BibTeX export still covers all saved cloud papers.
