# Development

PaperLoom is organized around user-facing features. The frontend uses React, TypeScript and Vite; the backend uses FastAPI and SQLite. Feature-specific UI, validation and query behavior stay with their feature. Shared code is limited to stable infrastructure and small UI primitives.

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

## Local development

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

## Check before publishing

- Build the frontend with TypeScript checks and run the backend's focused tests.
- Verify login, logout, blocked registration, search and persisted saved state. Read-only browsing stays available without login.
- Check narrow/mobile and desktop layouts, focus/keyboard access, long titles, empty search, error recovery, Chinese/English and theme persistence.
- Check metadata-only, editorial-example and source-grounded reading states separately. Source-grounded fields must link to the reviewed paper material. Cover artwork is application artwork, not an original paper figure.
- Exercise source parsing, repeat imports and upstream failure without dropping existing papers; verify actual channel and date semantics. Keep conference tracks and date-only deadlines distinct.
- Check the staged Git file list. Do not stage `.env*` except `.env.example`, private plans, account data, databases, logs, credentials or any `AGENTS.md`.

The initial feed combines a small bundled collection with two bounded official-source adapters and straightforward topic/order behavior. Wider ingestion, personalized ranking, model execution, registration, Zotero sync and a mini-program can be added behind the existing boundaries. Do not report these capabilities as live until implemented and tested.

Public docs describe the runnable application. Keep private development plans and server-specific notes local, and update existing docs rather than generating repeated report copies.
