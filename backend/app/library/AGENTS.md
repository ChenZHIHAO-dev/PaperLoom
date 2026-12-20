# Saved papers and notes

- Own the current user's bookmarks and notes. Resolve ownership from the session; never trust a request-supplied owner.
- Preserve notes and saved state across navigation, imports and restarts. Repeated operations should have deterministic results.
- Test guest rejection, cross-user isolation and persistence for affected changes.
- Resolve paper aliases to canonical IDs before writes; ownership still comes from the session. Identity merges preserve complete notes and OR saved flags with private recovery archives.
- Own private uploads in `local_library_papers`. The account comes from the session. Readers and administrators can import, edit, download and remove their own PDFs. Keep file bytes and metadata out of the public catalogue, discovery, search and shared exports.
- The unified library lists only owner PDFs and saved cloud papers. Use Discover for the public catalogue. Scope all reads/writes to the owner, apply search before paginating, and give local items distinct IDs. Duplicate uploads preserve titles and notes.
