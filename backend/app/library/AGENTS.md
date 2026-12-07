# Saved papers and notes

- Own the current user's bookmarks and notes. Resolve ownership from the session; never trust a request-supplied owner.
- Preserve notes and saved state across navigation, imports and restarts. Repeated operations should have deterministic results.
- Test guest rejection, cross-user isolation and persistence for affected changes.
- Resolve paper aliases to canonical IDs before writes; ownership still comes from the session. Identity merges preserve complete notes and OR saved flags with private recovery archives.
