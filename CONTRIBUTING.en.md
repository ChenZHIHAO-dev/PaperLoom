# Contributing

[简体中文](CONTRIBUTING.md) · [English](CONTRIBUTING.en.md)

PaperLoom uses feature branches and PRs. Main holds reviewed work. Local development, merging, image publication and server deployment are separate operations.

## Getting started

1. Read root/module `AGENTS.md`, [progress](docs/en/progress.md) and the relevant interface scope.
2. Create a task branch from current main, such as `feat/paper-search`. Keep updates to one task on that branch; start the next task after integration.
3. Start Docker development using [README](README.en.md#run-locally) and edit the host worktree. Each development environment owns its configuration and database.

Collaborators with write access push work branches directly; external contributions can use forks and PRs. See [development](docs/en/development.md#two-developer-example) for commands, a two-developer example and environment synchronization.

## Code and documentation conventions

- **Organize by feature.** Features own pages, forms, requests, state and business logic. Shared layers contain stable controls, transport, contracts and database foundations.
- **Keep changes focused.** Each PR has an explainable, verifiable goal; unrelated renames, formatting and dependency upgrades belong in separate work.
- **Check contracts first.** Explain compatibility for API fields, permissions, failures and schema changes; update affected frontend/backend types.
- **Explain constraints in comments.** Keep backend module/flow responsibilities clear and explain important decisions in parsing, version protection, authorization and recovery.
- **Verify behavior.** Run relevant backend tests and the production frontend build. For UI changes, inspect desktop/mobile, languages/themes and actual user flows.
- **Maintain paired docs.** Update Chinese/English guides with behavior, interface or release changes. Edit only `docs/progress.json` for status, then regenerate both views.
- **Keep environments separate.** Exclude real credentials, API keys, databases, logs and private working material from Git. Edit host source rather than live containers.

## PRs and review

Describe the purpose, visible behavior, verification and dependency/configuration/schema changes. Include relevant screenshots for UI work.

- The author verifies locally, pushes the branch and opens a PR targeting main.
- Another contributor reviews the diff, contracts and checks, and runs the corresponding version locally when behavior needs verification.
- Requested changes continue on the same branch/PR; relevant automated checks run again.
- `Approve` records acceptance. A subsequent `Merge` integrates code. Opening, approving or closing a PR does not itself merge it.

After integration, other work branches synchronize main and resolve conflicts. Do not create a new branch for every update to the same task. Image publication does not replace review or local verification.

## Automated checks and releases

| Stage | Current automation |
| --- | --- |
| Relevant code opens/updates a PR | Build the test environment and temporary production image, then check; no GHCR upload |
| Approve review | Record review acceptance; no direct image publication |
| Relevant code merges to main | Actions builds/verifies production, then uploads to GHCR |
| Publication succeeds | Server retains its current version until an operator deploys a chosen release |
| Documentation-only changes | Normally skip image workflows; run documentation checks and review |

Exact triggers are in the [workflow](.github/workflows/ci.yml). The README badge reports the latest matching main run. GHCR stores images; local/server Docker services run containers. See [deployment](docs/en/deployment.md) for server layout, version selection, pull/up, backup and rollback.
