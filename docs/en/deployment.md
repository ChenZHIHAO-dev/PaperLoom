# Deploy PaperLoom

[中文](../zh-CN/deployment.md) | [English](../en/deployment.md)

PaperLoom serves a built React frontend and a FastAPI API from one application process. SQLite holds the demo account, sessions and saved reading state. A reverse proxy terminates HTTPS. The application can run on a small CPU server; no GPU or model weights are required for this demo.

Two layouts are described below. Both keep the application on a loopback port and reuse public HTTPS port 443. The current demonstration service uses **Option A**: a locally built frontend plus source transfer, a server-side Python virtual environment, systemd/Uvicorn, and Caddy. It was not deployed from a locally built Docker image. The team container workflow uses **Option B** for image validation and subsequent image-based releases.

For local team work use the default Docker development workflow in [development](development.md). This page covers production and image delivery. Actual shared-server addresses and project boundaries are provided separately in a private local operator guide.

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

The multi-stage Dockerfile builds the frontend in Node 22 and copies only its production output into the Python 3.12 application image. The final `app` target runs as an unprivileged user with an application health check. Development targets are selected by `compose.dev.yaml`; production uses `compose.yaml` with no source bind mounts.

Use a production `.env.local` with your domain and secure cookies. Compose overrides `DB_PATH` to `/data/paperloom.sqlite3` in the persistent `paperloom-data` volume. The development project has a separate data volume. Build and verify an image before deployment:

```sh
docker compose config --quiet
docker compose build app
docker compose up -d --no-build --wait
docker compose ps
curl --fail http://127.0.0.1:8091/api/v1/health
```

The default image tag is `paperloom:local`. Set `APP_VERSION` in the shell to a release name or commit ID; set `PAPERLOOM_IMAGE` when using a registry/repository name. For example, a shell value `APP_VERSION=course-demo` produces `paperloom:course-demo`. In PowerShell, set it with `$env:APP_VERSION='course-demo'`; in a POSIX shell, use `export APP_VERSION=course-demo`.

Point Caddy at the application's loopback port as above. `APP_PORT` changes the host port; the container continues listening on 8091. Changing an image does not require exposing a new public port or replacing other proxy sites.

### Image delivery and reuse

Build for the target machine's platform. The following example creates a Linux amd64 image; use the architecture required by the receiving server. Create the ignored `.local/delivery/` directory first:

```sh
docker build --platform linux/amd64 --target app -t paperloom:course-demo .
docker image save --output .local/delivery/paperloom-course-demo.tar paperloom:course-demo
```

On the receiving machine, prepare its own `.env.local`, load the archive, set `APP_VERSION=course-demo` in that shell, and start the exact image without building again:

```sh
docker image load --input paperloom-course-demo.tar
docker compose up -d --no-build --wait
```

Deliver the image archive, `compose.yaml`, `.env.example` and this usage guide. Record the source commit, image tag, image ID, platform and checks run. The image archive contains application layers; the database volume and real credentials are managed separately. Use `docker image save/load` to transfer the image; retain the tested tag rather than rebuilding a different artifact on the server.

### Switching an existing systemd deployment

First run the container on an unused loopback port, such as shell value `APP_PORT=18091`, and check its health and main user flow. Keep the current service running during this test. Use a consistent SQLite backup and a separate test data volume when checking existing data; do not run two applications against the same live database.

For the cutover, stop PaperLoom writes, take a final SQLite backup, restore it into the container's data volume with ownership suitable for UID 10001, and verify it. Change only the PaperLoom reverse-proxy upstream to the container port, validate and reload the proxy, then repeat public checks. Keep the stopped systemd service and recoverable database backup for rollback. Other sites and the proxy's TLS setup remain in place.

## Verify and operate

Check public browsing, login, closed registration, search, a saved paper, a note, export and logout. Check a mobile viewport, English/Chinese and all appearance modes. Refresh a paper detail URL to verify SPA routing. Search covers bundled records and bounded official-source imports. Check reading scope and source links separately: imported metadata, editorial examples and source-grounded excerpts have different coverage. No paid model API runs implicitly. Trigger one administrator source refresh and verify its final status and actual channel, including fallback or failure details.

For systemd:

```sh
sudo systemctl status paperloom --no-pager
sudo journalctl -u paperloom -n 60 --no-pager
```

For Compose, use `docker compose logs --tail=60 app`. Avoid copying private request payloads or credentials into bug reports.

Back up the database consistently using SQLite's online backup API; a running WAL database must not be backed up by copying only its main file. Keep backups outside the public source tree and verify a restore. Before an update, retain one recoverable application version and one current database backup. Preserve `.env.local` and the data directory, deploy the tested build, restart only PaperLoom, then repeat the health and reading checks.

To roll back a failed proxy change, restore the previous PaperLoom block/configuration, validate, then reload. To disable PaperLoom, stop its service and remove only its site block. Other projects continue using the shared proxy.

Configuration references: [Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy), [automatic HTTPS requirements](https://caddyserver.com/docs/automatic-https), and [systemd execution environment](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html).

Container references: [Docker multi-stage builds](https://docs.docker.com/build/building/multi-stage/), [Compose file workflows](https://docs.docker.com/compose/how-tos/multiple-compose-files/), [image save](https://docs.docker.com/reference/cli/docker/image/save/), and [image load](https://docs.docker.com/reference/cli/docker/image/load/).
