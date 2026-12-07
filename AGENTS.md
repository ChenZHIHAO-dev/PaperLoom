# PaperLoom contributor instructions

These version-controlled instructions are shared by human contributors and coding agents. Follow the nearest `AGENTS.md` for the files you edit.

## Product and scope

- Start with [the language index](docs/README.md), [handoff](docs/en/handoff.md), the single progress source `docs/progress.json`, and the target module. Read [requirements](docs/en/requirements.md), [architecture](docs/en/architecture.md), [technical plan](docs/en/technical-plan.md) and [roadmap](docs/en/roadmap.md) for scope. Keep implemented behavior separate from planned work.
- PaperLoom is a bilingual desktop/mobile web application for discovering and reading research papers. The current feed combines curated records, resumable manual/scheduled collection, platform-specific paging and publication bibliography links with topic/time ordering.
- Registration is closed. Administrator credentials come from environment configuration. Persisted schedules use unified directions and bounded paging; fixed catalogs cover registered editions. Conservative cross-source canonical IDs preserve native bibliographies and old links. Development acceptance uses an explicitly reduced 300-paper sample with collection off; broad population coverage, fuzzy identity resolution, personalized ranking, automatic analysis and training remain separate work.

## Functional boundaries

- Organize frontend and backend by feature: auth, discover/feed, search, papers, library, topics, conferences, preferences, sources and export.
- Each feature owns its forms, queries, styling and business state. Similar appearance alone does not justify coupling different workflows.
- Share stable primitives: semantic design tokens, small controls/icons, transport, public data contracts, database connection and security utilities.
- Cross-feature calls use explicit public service/API contracts. Keep the application entry focused on composition.
- Maintain a shared `AGENTS.md` in each functional module when its responsibilities change.

## Collaboration and progress

- Use feature branches and checked PRs for changes; coordinate file ownership before parallel work. Keep the root README focused on product previews, local use, the source tree, a short collaboration overview and documentation links. CONTRIBUTING files are concise contribution entry points; detailed development, design, release procedures and progress belong in docs.
- Edit code in the host Git worktree. Docker Compose is the default team runtime with mounted-source reload; native development is optional. Do not hand-edit container files.
- `docs/progress.json` is the single maintained source of capability status, unassigned/claimed work items and milestone history. Edit it, then run `python tools/render_progress.py` and `python tools/render_progress.py --check`. Do not hand-edit the generated progress views.
- Only the current milestone may refer to main. Pin it to the published commit before creating the next milestone. Record actual outcomes/checks; never mark the whole backlog complete or claim every task.
- Keep `docs/zh-CN/` and `docs/en/` paired; AGENTS files stay English. Shared-server details are handed over in a private local guide.

## Skills and development cycle

- Use the module-to-skill map in [development guidance](docs/en/development.md#skills-and-work-cycle). Resolve a skill through the installed skill catalog and read its `SKILL.md` and required references before applying it. Use names and portable instructions in shared docs.
- Skills support development and research workflows; website runtime capabilities require their own implementation. Record which source material and checks were actually used.
- Delegate independent tasks with explicit file ownership, interfaces and acceptance checks. One integration owner reconciles contracts and release artifacts.
- Work in bounded cycles: read requirements and relevant skill -> implement -> run focused checks -> inspect real data/UI -> fix observed issues -> rerun affected checks.
- Stop when acceptance checks pass. Use explicit timeouts and retry limits for upstream services; do not invent data to fill a failed step.

## UI and reading content

- Read `DESIGN.md` and follow `docs/en/design.md`: white and neutral-gray surfaces, restrained blue actions, natural Chinese spacing and layered graphite dark surfaces. Keep language and appearance settings inside My. Use paper-specific vocabulary, including 发现、收藏、会期、我的. Planned actions use the shared FeatureNotice instead of simulated results.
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
