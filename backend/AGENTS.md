# Backend conventions

- Split business behavior by feature. Shared infrastructure contains database/configuration/security utilities, not workflow-specific state.
- Keep route validation, queries and service responsibilities explicit. Cross-feature access uses public contracts.
- Update API contracts and the corresponding frontend types when fields change.
- Run focused backend tests from `backend/` with `python -m pytest -q`; install development dependencies when setting up the test environment.
- Keep credentials, SQLite files, caches and virtual environments out of Git. Shared module instructions belong in version control.
- Use the repository's `docs/en/development.md` for skill selection and verification. Update existing docs and keep temporary material under ignored `.local/`.

- Maintain useful Chinese comments/docstrings for responsibilities, inputs/outputs, constraints and design reasons. Explain non-obvious behavior rather than narrating each line; update comments with code.
