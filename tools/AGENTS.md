# Documentation tools

- Keep documentation generators dependency-free and deterministic.
- `docs/progress.json` is the single maintained progress source. Generate both language views with `python tools/render_progress.py`; use `--check` in review to detect stale output.
- Validate identifiers, statuses and language fields before writing. Do not derive completion from checkbox counts or invent a project-wide completion percentage.
- Keep this directory for reusable project tools; place experiments and run logs under ignored `.local/`.
- Catalog maintenance CLIs stay thin wrappers around feature services, default to preview/read-only checks, and require explicit apply plus a consistent recovery backup for reductions. Reports contain public counts and identifiers, never user credentials or private note contents.
