# PaperLoom contributor instructions

These version-controlled instructions are shared by human contributors and coding agents. Follow the nearest `AGENTS.md` for the files you edit.

## Product and scope

- Start with [the documentation index](docs/README.md), [requirements](docs/requirements.md), [architecture](docs/architecture.md), and [roadmap](docs/roadmap.md). Keep implemented behavior separate from planned work.
- PaperLoom is a bilingual desktop/mobile web application for discovering and reading research papers. The current feed combines curated records with bounded official-source imports and topic/time ordering.
- Registration is closed. Administrator credentials come from environment configuration. Model ranking, automatic full-paper analysis and training remain separate work until implemented and verified.

## Functional boundaries

- Organize frontend and backend by feature: auth, discover/feed, search, papers, library, topics, conferences, preferences, sources and export.
- Each feature owns its forms, queries, styling and business state. Similar appearance alone does not justify coupling different workflows.
- Share stable primitives: semantic design tokens, small controls/icons, transport, public data contracts, database connection and security utilities.
- Cross-feature calls use explicit public service/API contracts. Keep the application entry focused on composition.
- Maintain a shared `AGENTS.md` in each functional module when its responsibilities change.

## Skills and development cycle

- Use the module-to-skill map in [development guidance](docs/development.md#skills-by-task). Resolve a skill through the installed skill catalog and read its `SKILL.md` and required references before applying it. Use names and portable instructions in shared docs.
- Skills support development and research workflows; website runtime capabilities require their own implementation. Record which source material and checks were actually used.
- Delegate independent tasks with explicit file ownership, interfaces and acceptance checks. One integration owner reconciles contracts and release artifacts.
- Work in bounded cycles: read requirements and relevant skill -> implement -> run focused checks -> inspect real data/UI -> fix observed issues -> rerun affected checks.
- Stop when acceptance checks pass. Use explicit timeouts and retry limits for upstream services; do not invent data to fill a failed step.

## UI and reading content

- Follow `docs/design.md`: airy white surfaces, subtle cool borders and restrained blue/violet accents, with layered dark surfaces. Keep language and appearance settings inside My. Use paper-specific vocabulary, including 发现、收藏、会期、我的.
- Preserve Chinese/English, keyboard focus, touch targets, readable contrast, deep links and responsive layouts.
- Distinguish metadata-only records, abstract excerpts, editorial examples and reviewed full-text material. Motivation, problem evidence, method and evaluation need source locators when asserted.
- Preserve paper versions, original titles, author completeness, actual acquisition channels and date semantics. A card illustration is not an extracted paper figure.

## Quality, documentation and repository hygiene

- Run the production frontend build and relevant backend tests. For UI changes, inspect desktop/mobile and applicable language/theme states in a real browser.
- Verify the changed user flow, including identity changes and failures. Preserve user-owned bookmarks, notes and other deployed services.
- Track shared requirements, architecture, roadmap, usage docs and `AGENTS.md`. Keep them aligned with the code.
- Keep personal configuration, secrets, databases, runtime logs, local screenshots and private working notes out of commits. Inspect staged files before publishing.
- Place temporary project material under ignored `.local/`; maintain existing documentation rather than creating duplicate reports, timestamped copies or top-level `.codex-*` folders.
- Build and test before deployment. Inspect shared reverse proxies and listeners, validate configuration, and preserve unrelated projects.
