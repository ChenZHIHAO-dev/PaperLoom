# Documentation conventions

- Keep `docs/zh-CN/` and `docs/en/` as paired full documents; the root index selects a language. AGENTS files remain English.
- Maintain one subject owner: requirements defines targets, architecture current structure, technical-plan the core design, roadmap sequencing, handoff onboarding, development workflow, deployment operations and design the visual baseline.
- `docs/progress.json` is the single maintained source for statuses, ownership and milestones. Run `python tools/render_progress.py` after editing and `--check` before committing. Generated progress pages are not edited by hand.
- Keep only the current milestone on main; pin older milestone references to their published commits. Record actual checks and unfinished scope without invented completion percentages.
- Keep commands, examples, paths and API claims aligned with code. Source integration is bounded; full ingestion, recommendation and automatic analysis remain distinct tasks until verified.
- Use portable examples. Personal configuration, credentials, actual server addresses, SSH aliases and run logs stay outside public documentation.
- Update both language versions in the same change. Avoid timestamped copies, repeated final reports and duplicate flat document bodies. Check relative links after moves.

- Keep the root README for previews, local setup, usage, the source tree, a short collaboration overview and documentation links. Keep CONTRIBUTING entry points concise, with detailed commands in the development guide. Do not put assignments, backlog details or production procedures in README. Do not create a separate work-allocation document; keep status in the progress source.
