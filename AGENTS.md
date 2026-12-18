# PaperLoom contributor instructions

These version-controlled instructions are shared by human contributors and coding agents. Follow the nearest `AGENTS.md` for the files you edit.

## Personal analysis and advanced filters

- My shows a compact personal analysis overview with three allowance/paper metrics and one automation button; tasks, configuration and usage open dialogs. Owner-scoped events invalidate only affected visible information, without fixed client polling; successful/failed tasks remain separate.
- Each signed-in user owns their API profile, daily allowance, automation, tasks and token statistics in My. The database is the only runtime source for model configuration; saving applies immediately without editing environment files or enabling automation. New accounts start unconfigured. Keep source/publication schedules independent. Keys stay in owner-only server storage and never enter GET/validation responses, browser storage, logs or model source text.
- AI chat is an owner-only text/image/document feature using that personal profile and the same UTC allowance. Explicit sends authorize one request; optional single-paper contexts and validated private attachments remain in persistent multi-turn history. PDF/TXT/Markdown/DOCX documents use separate immutable storage and complete extracted text, without image/OCR claims. Upload, preview, rename and read/reconnect are model-free. New paper work can include bounded real PDF page images with truthful coverage; old text results never acquire visual claims or implicit regeneration. Chat usage stays separate from analyzed-paper counts; web tools and multi-paper retrieval remain outside the contract.
- Reader translation uses the displayed source version and actual textual pages/blocks. Explicit page, full-material and selection requests share personal model settings and allowance, with an owner-scoped translation cache and separate usage totals. Opening, browsing and switching language are model-free. Clipboard image paste in both chat composers uses the existing attachment queue without sending a model request.
- Personal whole-text jobs reuse the engine with explicit ownership. Apply ownership filters before public lookup, scheduling, quota aggregation and cache reuse; matching model/material never authorizes sharing another account's reading. Preserve legacy shared publications and charges. Reading stays GET-only, preferring the current user's saved result and retaining it during replacement.
- Manual actions use an expiring read-only preview and idempotent confirmation. Cancel only work not sent to the model and retain actual/uncertain charges. Budget/switch edits must not invalidate authorized manual work; API/material changes require a new preview. Paid tests still require their actual scope of authorization.
- Discover filters topic any/all, venue kind/name, evidenced formal year, recorded citation thresholds and explicit Best Paper/Oral before pagination. Unknown metadata is not zero or a guessed award/year. Display real coverage and empty results; never fabricate data for a filter demonstration.

## Product and scope

- Start with [the language index](docs/README.md), [handoff](docs/en/handoff.md), the single progress source `docs/progress.json`, and the target module. Read [requirements](docs/en/requirements.md), [architecture](docs/en/architecture.md), [technical plan](docs/en/technical-plan.md) and [roadmap](docs/en/roadmap.md) for scope. Keep implemented behavior separate from planned work.
- PaperLoom is a bilingual desktop/mobile web application for discovering and reading research papers. The current feed combines curated records, resumable manual/scheduled collection, platform-specific paging and publication bibliography links with topic/time ordering.
- Public registration creates reader accounts with isolated private data and can be disabled by the deployment. Administrator bootstrap credentials stay in environment configuration. Persisted topic schedules, platform paging and conservative canonical IDs preserve native bibliography/old links. DATA-01 passed a bounded 300-paper sample; ANA development retains the authorized 205 complete-abstract subset with collection off. Broad coverage, fuzzy identity review, recommendation and training remain separate. ANA-01 uses narrative-v1: one whole-material bilingual API request, a versioned system instruction, basic format/nonempty-field checks and a persistent four-section reading. Acquire complete body text first; only retrieval/parsing failure permits complete-abstract fallback with recorded scope. Connected prose replaces numbered claims. Optional real IDs resolve to frozen original quotations; unknown references are dropped privately without blocking prose. Output is AI-generated, not strictly fact-verified. Existing qualified readings, historical failures, private data and billing ledgers remain intact; neither prompts nor offline fixtures establish broad live quality. A separate paste-material reading panel remains deferred. Never imply human sign-off from an agent source review.

## Functional boundaries

- Organize frontend and backend by feature: auth, discover/feed, search, papers, library, topics, conferences, preferences, sources, personal chat and export.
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
- Distinguish metadata-only records, abstract excerpts, editorial examples and reviewed full-text material. Motivation, problem evidence, method and evaluation request optional real source locators; unresolved references do not block narrative prose or establish scientific verification.
- Preserve paper versions, original titles, author completeness, actual acquisition channels and date semantics. A card illustration is not an extracted paper figure.

## Quality, documentation and repository hygiene

- Run the production frontend build and relevant backend tests. For UI changes, inspect desktop/mobile and applicable language/theme states in a real browser.
- Verify the changed user flow, including identity changes and failures. Preserve user-owned bookmarks, notes and other deployed services.
- Track shared requirements, architecture, roadmap, usage docs and `AGENTS.md`. Keep them aligned with the code.
- Keep personal configuration, secrets, databases, runtime logs, local screenshots and private working notes out of commits. Inspect staged files before publishing.
- Place temporary project material under ignored `.local/`; maintain existing documentation rather than creating duplicate reports, timestamped copies or top-level `.codex-*` folders.
- Build and test before deployment. Inspect shared reverse proxies and listeners, validate configuration, and preserve unrelated projects.

- For ANA-01 use the repository skill [.agents/skills/paperloom-fulltext-analysis/SKILL.md](.agents/skills/paperloom-fulltext-analysis/SKILL.md). Runtime rules belong in `narrative.py`/`policies/narrative.md`; a model does not read skill files by itself. Retired execution/repair tools are not runtime dependencies. Historical successes, failures and charges remain readable without relabeling or regeneration. The reading UI omits verbose text-scope/generation disclaimers and repeated per-section abstract buttons at the user's request; retain provenance metadata, real source links, related passages and the Abstract & sources tab. The requested image coverage shows actual saved pages and omissions without implying legacy readings saw images.
