# Deploy PaperLoom

PaperLoom serves a built React frontend and a FastAPI API from one application process. SQLite holds the demo account, sessions and saved reading state. A reverse proxy terminates HTTPS. The application can run on a small CPU server; no GPU or model weights are required for this demo.

Two supported layouts are described below. Use the one that matches your host. Both keep the application on `127.0.0.1:8091` and reuse public HTTPS port 443.

## Runtime configuration

Copy `.env.example` to `.env.local` and set values for your deployment. `.env.local` is ignored by Git and excluded from the container image.

```dotenv
ADMIN_USERNAME=your-admin-name
ADMIN_PASSWORD=your-local-password
DB_PATH=/var/lib/paperloom/paperloom.sqlite3
COOKIE_SECURE=true
ALLOWED_ORIGINS=https://papers.example.com
```

The demo uses administrator login and keeps registration closed. Credentials initialize the administrator; they are not included in public source. Session tokens are stored as HTTP-only cookies. Use `COOKIE_SECURE=false` only for local HTTP development.

## Option A: existing Linux host with Caddy and systemd

Requirements: Python 3.12+, Python venv/pip support, systemd, Caddy, a domain pointing to the host, and permission to add a service. Node is only needed where the frontend is built.

Build and test before deploying:

```sh
cd frontend
npm ci
npm run build
cd ..
```

Transfer the source and `frontend/dist/` to `/opt/paperloom`. Exclude `.git/`, `.env*`, `AGENTS.md`, `.local/`, `node_modules/`, local virtual environments, databases and logs. Transfer the production `.env.local` separately through your authenticated connection. Never use a web-accessible directory for secrets.

Create an isolated runtime account and environment. These commands assume `/opt/paperloom` already contains the application:

```sh
id paperloom >/dev/null 2>&1 || sudo useradd --system --home-dir /opt/paperloom --shell /usr/sbin/nologin paperloom
python3 -m venv /opt/paperloom/.venv
/opt/paperloom/.venv/bin/python -m pip install -r /opt/paperloom/backend/requirements.txt
sudo chown root:paperloom /opt/paperloom/.env.local
sudo chmod 640 /opt/paperloom/.env.local
sudo install -m 644 /opt/paperloom/deploy/paperloom.service /etc/systemd/system/paperloom.service
sudo systemctl daemon-reload
sudo systemctl enable --now paperloom
curl --fail http://127.0.0.1:8091/api/v1/health
```

The service creates `/var/lib/paperloom` for persistent state and limits runtime writes to that directory. Application code must be readable by the `paperloom` user. If using a different path or port, update both the service and proxy configuration together.

Add the site from `deploy/Caddyfile.example` to the existing Caddy configuration, replacing the example domain. Preserve existing site blocks. Caddy handles TLS when DNS and inbound ports 80/443 are reachable:

```sh
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl reload caddy
curl --fail https://papers.example.com/api/v1/health
```

A separate public application port is unnecessary. Test existing sites after the reload as well as the new site. If the shared proxy is Nginx instead, add a separate `server_name` and proxy to the same loopback address; retain its existing certificate and reload workflow.

## Option B: Docker Compose

The repository Dockerfile builds the frontend and serves it with the API. Use a production `.env.local` with your domain and secure cookies. Compose overrides `DB_PATH` to its persistent `/data` volume.

```sh
docker compose up -d --build
docker compose ps
curl --fail http://127.0.0.1:8091/api/v1/health
```

Point Caddy at `127.0.0.1:8091` as above. `APP_PORT` in the shell may change the published loopback port; update the proxy if you do so. Do not install Docker solely to match this example when an existing host can run Option A cleanly.

## Verify and operate

Check public browsing, login, closed registration, search, a saved paper, a note, export and logout. Check a mobile viewport, English/Chinese and all appearance modes. Refresh a paper detail URL to verify SPA routing. Search results and reading explanations in this version come from the bundled demo collection; no paid model API runs implicitly.

For systemd:

```sh
sudo systemctl status paperloom --no-pager
sudo journalctl -u paperloom -n 60 --no-pager
```

For Compose, use `docker compose logs --tail=60 app`. Avoid copying private request payloads or credentials into bug reports.

Back up the database consistently using SQLite's online backup API; a running WAL database must not be backed up by copying only its main file. Keep backups outside the public source tree and verify a restore. Before an update, retain one recoverable application version and one current database backup. Preserve `.env.local` and the data directory, deploy the tested build, restart only PaperLoom, then repeat the health and reading checks.

To roll back a failed proxy change, restore the previous PaperLoom block/configuration, validate, then reload. To disable PaperLoom, stop its service and remove only its site block. Other projects continue using the shared proxy.

Configuration references: [Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy), [automatic HTTPS requirements](https://caddyserver.com/docs/automatic-https), and [systemd execution environment](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html).
