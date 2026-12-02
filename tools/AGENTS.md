# Documentation tools

- Keep documentation generators dependency-free and deterministic.
- `docs/progress.json` is the single maintained progress source. Generate both language views with `python tools/render_progress.py`; use `--check` in review to detect stale output.
- Validate identifiers, statuses and language fields before writing. Do not derive completion from checkbox counts or invent a project-wide completion percentage.
- Keep this directory for reusable project tools; place experiments and run logs under ignored `.local/`.
