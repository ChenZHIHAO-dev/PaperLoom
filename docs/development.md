# Development

PaperLoom is organized around user-facing features. The frontend uses React, TypeScript and Vite; the backend uses FastAPI and SQLite. Feature-specific UI, validation and query behavior stay with their feature. Shared code is limited to stable infrastructure and small UI primitives.

Read the [documentation index](README.md), [requirements](requirements.md), [architecture](architecture.md), and [roadmap](roadmap.md) for shared scope and implementation status. The root and module-level `AGENTS.md` files are tracked collaboration conventions. Read the closest instructions for the files you edit and update them when a module's responsibility changes.

## Module boundaries

```text
frontend/src/
  features/          discovery, search, paper reader, library, auth, settings, conferences
  shared/            transport, common types, icons and stable primitives
backend/app/
  auth/              login and sessions
  papers/            paper catalog and detail contract
  feed/              replaceable discovery strategy
  search/            search behavior
  library/           saved papers and notes
  topics/            topic metadata
  deadlines/         conference directory
  sources/           official-source adapters, cached imports and background jobs
  export/            bibliographic export
  ...                settings, database and application entry
deploy/              generic reverse-proxy and service templates
docs/                usage-oriented engineering documentation
```

Use the implementation's actual module names when adding features. A search input and a login form may look similar but keep their behavior and validation separate. Reuse a low-level control when its contract is stable; do not turn unrelated workflows into a shared component with many feature switches.

The application entry assembles routes and layout. A feature should use its public service/API instead of importing another feature's private UI or database details. Recommendation strategy is a replaceable backend service; frontend card rendering should not depend on the scoring algorithm.

## Team workflow

Use a shared Docker configuration to reproduce runtime dependencies; use native development when local debugging is more convenient. Every contributor works in a branch and validates the production image before release. Source changes, image versions and deployed versions are recorded separately.

| Configuration | Runtime | Data | Change handling |
| --- | --- | --- | --- |
| `compose.dev.yaml` | Node 22 Vite and Python 3.12 Uvicorn reload | `paperloom-dev` project, separate `dev-data` volume | Bind-mounted source; dependency changes require rebuild |
| Native | Local Node/Python | Configured local database path | Vite/Uvicorn reload |
| `compose.yaml` | One production image, built frontend and API | `paperloom` project, `paperloom-data` volume | Build/tag a new image and recreate the application |

## Docker development

Requires a running Linux-container Docker engine and Docker Compose. Create `.env.local` from `.env.example`, set your own administrator credentials, and run from the repository root:

```sh
docker compose -f compose.dev.yaml config --quiet
docker compose -f compose.dev.yaml up --build
```

Open `http://127.0.0.1:5173`. The Vite service forwards `/api` to the backend service at `http://backend:8091`; native Vite retains `http://127.0.0.1:8091`. `API_PROXY_TARGET` is server-side development configuration, not a frontend API credential.

The backend mounts `backend/app` and `backend/tests`; the frontend mounts `src`, `public` and its entry/config files. Container dependencies remain in the image, so host `node_modules` and virtual environments do not replace them. The frontend uses polling for bind-mounted file changes on Docker Desktop. Credentials are passed only to the backend.

Run the affected backend tests and inspect logs:

```sh
docker compose -f compose.dev.yaml exec backend python -m pytest -q -p no:cacheprovider
docker compose -f compose.dev.yaml logs --tail=60 backend frontend
```

Changes to requirements, `package.json` or the lockfile require `docker compose -f compose.dev.yaml up --build`. Stop this environment with `docker compose -f compose.dev.yaml down`; its data volume is retained. Use `DEV_WEB_PORT` and `DEV_API_PORT` in the shell when the default host ports are occupied. Use this file on its own: it is not an override for the production Compose file.

## Native development

Create `.env.local` from `.env.example`, set an administrator password and use a local database path. Start the backend from `backend/`:

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8091 --reload
```

On Windows, replace `.venv/bin/python` with `.venv\Scripts\python.exe`. In another terminal:

```sh
cd frontend
npm ci
npm run dev
```

Vite proxies `/api` to the local backend. Production uses the compiled frontend from `frontend/dist/` and the same API origin.

## Production image validation

From the repository root, build the final `app` target and check its health and main user flow before a release:

```sh
docker compose build app
docker compose up -d --no-build --wait
docker compose ps
```

The default image is `paperloom:local`. Set `APP_VERSION` in the shell for a versioned tag; `PAPERLOOM_IMAGE` can supply a registry/repository name. Use the same tested tag for deployment and course delivery. The development and production database volumes are independent. When testing alongside another local service, use a different `APP_PORT` or stop that service first. See [deployment](deployment.md) for save/load and server cutover.

## Git collaboration

This repository uses the SHA-256 object format. Use a Git version that supports that format. Some GUI clients and Explorer overlays may not recognize it; check repository state with Git commands:

```sh
git rev-parse --show-object-format
git fetch origin
git status --short --branch
git log --oneline --decorate -5
```

An absent Explorer icon does not mean a push failed. Do not rewrite the repository format or history to obtain an icon.

## Skills by task

Select a skill because its workflow fits the task. Find it in your coding agent's installed skill catalog, read its `SKILL.md` and required resources, and follow its preparation and audit steps. Shared documentation uses skill names instead of a contributor's absolute paths. If a skill is unavailable, state which workflow and checks were actually performed. These skills assist development and research; they do not add runtime features to the website.

| Module or task | Useful skills | Expected work and verification |
| --- | --- | --- |
| Discovery, search, saved papers and My | `frontend-design`, `ui-ux-pro-max` | Match the neutral visual system; inspect actual desktop/mobile, language/theme, empty and long-content states |
| Official-source imports | `nature-literature-pipeline`, `nature-academic-search` | Verify the official acquisition channel, limits, identifiers and date semantics; test parsing, duplicates, older versions and failure retention |
| Metadata and bibliographic export | `nature-ref-verifier` | Compare source fields and publication status; preserve incomplete authors and unknown fields in exported records |
| Problem/evidence/method/evaluation cards | `nature-paper-card` | Inventory the supplied material and its evidence; use required preparation/audit scripts for PDF input; expose reviewed scope and stable locators |
| Requested in-depth method explanation | `nature-paper-xray` | Explain design choices, equations and evidence using the actual paper; keep unreported information unknown |
| Bilingual reading, PDF and figure mapping | `nature-reader`, `pdf:pdf` | Obtain permitted source material, preserve page/section/figure anchors, and inspect extraction order and layout |
| Browser interaction checks | `playwright`; `web-design-guidelines` for a focused UI audit | Exercise the changed flow in a real browser, including authentication transitions, persistence, keyboard focus and responsive layout |
| Requirements and project documentation | `codegen-doc` | Describe actual code and workflows, separate implementation from plans, and maintain the existing documentation links |
| Architecture and data-flow diagrams | `codegen-diagram` or `drawio-skill` | Update existing editable diagrams when interfaces or deployment change; check them against the actual components |
| Future Zotero integration | `zotero:Zotero` | Probe the intended connection and verify real imported/exported records; do not imply synchronization before it exists |

Authentication, database correctness and deployment also require framework/vendor documentation and focused code tests; a UI or research skill does not replace those checks.

## Working cycle

Define the change's feature, affected files, input/output contract and acceptance checks before delegating. Independent frontend, backend and source-verification tasks may run in parallel with separate file ownership. One contributor integrates interface changes and release artifacts.

Use bounded iterations: read requirements and relevant instructions, implement, run focused checks, inspect real data/UI, fix observed failures, and rerun the affected checks. End the iteration when its acceptance checks pass. Keep upstream timeouts and retries explicit.

Place temporary material under ignored `.local/`; do not create top-level `.codex-*` folders or repeated backup/report variants. Update the existing shared requirement, architecture or roadmap document when scope changes. Personal run logs and production configuration remain local.

To check backend behavior, install `backend/requirements-dev.txt` in the backend environment and run `python -m pytest -q` from `backend/`. Run `npm run build` from `frontend/` for TypeScript and the production bundle. Choose additional browser checks according to the changed flow.

## Check before publishing

- Build the frontend with TypeScript checks and run the backend's focused tests.
- Build and run the production image for release checks; a successful native run does not record an image validation.
- Verify login, logout, blocked registration, search and persisted saved state. Read-only browsing stays available without login.
- Check narrow/mobile and desktop layouts, focus/keyboard access, long titles, empty search, error recovery, Chinese/English and theme persistence.
- Check metadata-only, editorial-example and source-grounded reading states separately. Source-grounded fields must link to the reviewed paper material. Cover artwork is application artwork, not an original paper figure.
- Exercise source parsing, repeat imports and upstream failure without dropping existing papers; verify actual channel and date semantics. Keep conference tracks and date-only deadlines distinct.
- Check the staged Git file list. Shared product docs and `AGENTS.md` belong in Git; `.env*` except `.env.example`, personal working notes, account data, databases, runtime logs and credentials do not.

The initial feed combines a small bundled collection with two bounded official-source adapters and straightforward topic/order behavior. Wider ingestion, personalized ranking, model execution, registration, Zotero sync and a mini-program can be added behind the existing boundaries. Do not report these capabilities as live until implemented and tested.

Public docs describe the runnable application and its clearly marked development plans. Keep personal working notes and server-specific configuration local, and update existing docs rather than generating repeated report copies.
