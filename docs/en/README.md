# PaperLoom documentation

[中文](../zh-CN/README.md) | [English](../en/README.md)

New contributors should read [handoff](handoff.md) and [progress](progress.md), start Docker and select one unassigned task.

| Document | Content |
| --- | --- |
| [User guide](usage.md) | Browsing, search, reading, saving, source refresh and common situations |
| [Contributing](../../CONTRIBUTING.en.md) | Feature branches, PR review, development rules and documentation maintenance |
| [New contributor handoff](handoff.md) | Reading order, startup and code map |
| [Progress and milestone history](progress.md) | Current scope, checkboxes, task claims and milestone changes |
| [Requirements](requirements.md) | FR-01 through FR-36 targets and acceptance |
| [Architecture](architecture.md) | Current services, modules, data and source jobs |
| [Technical plan](technical-plan.md) | Acquisition plus recommendation/analysis subproblems and references |
| [Development](development.md) | Default Docker workflow, branches, checks, skills and progress updates |
| [Frontend design rules](design.md) | Color, bilingual type, responsive cards, dialogs and mobile navigation; agent entry: [DESIGN.md](../../DESIGN.md) |
| [Deployment and image delivery](deployment.md) | Server layout, Actions/GHCR steps, pull/up, backup and rollback |
| [Roadmap](roadmap.md) | DATA-01 → REC-01/ANA-01 and later acceptance |

## Maintenance

Update status and milestones only in [progress.json](../progress.json), then render both views. Update other same-name documents as a pair and commit code/interface and documentation changes together. Run `python tools/render_progress.py --check` to detect stale progress views.

Read the target module's English `AGENTS.md` before editing. Personal configuration, actual server details, databases and runtime logs remain local; public docs use portable examples.
