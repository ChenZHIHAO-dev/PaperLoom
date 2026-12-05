#!/usr/bin/env bash
# Build/test one app image. The caller may push this exact tag after success.
set -Eeuo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
image=${1:?Usage: bash deploy/ci-verify.sh IMAGE [COMMIT] [SOURCE_URL]}
commit=${2:-${GITHUB_SHA:-$(git rev-parse HEAD)}}
source_url=${3:-${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY:?Set GITHUB_REPOSITORY or supply SOURCE_URL}}
[[ "$commit" =~ ^[0-9a-f]{64}$ ]] || { echo 'Expected a full SHA-256 source commit.' >&2; exit 1; }
[[ $(git rev-parse HEAD) == "$commit" ]] || { echo 'Source commit does not match checkout.' >&2; exit 1; }
[[ "$image" == *":$commit" ]] || { echo 'Image must be tagged with the full source commit.' >&2; exit 1; }
[[ "$source_url" == https://* ]] || { echo 'Expected an HTTPS source URL.' >&2; exit 1; }

# Unique names; cleanup never touches development/production containers or volumes.
suffix="${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-1}-$$-${RANDOM}"
test_image="paperloom-ci-tests:$suffix"
test_container="paperloom-ci-tests-$suffix"
app_container="paperloom-ci-app-$suffix"
cleanup() {
    status=$?
    trap - EXIT
    docker container rm -f "$test_container" "$app_container" >/dev/null 2>&1 || true
    docker image rm "$test_image" >/dev/null 2>&1 || true
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

docker build --platform linux/amd64 --target api-dev --tag "$test_image" .
docker run --rm --name "$test_container" --platform linux/amd64 \
    "$test_image" python -m pytest -q -p no:cacheprovider

docker build --platform linux/amd64 --target app --tag "$image" \
    --label "org.opencontainers.image.source=$source_url" \
    --label "org.opencontainers.image.revision=$commit" .
[[ $(docker image inspect "$image" --format '{{.Os}}/{{.Architecture}} {{.Config.User}}') == 'linux/amd64 paperloom' ]]
docker run --detach --name "$app_container" --platform linux/amd64 \
    --read-only --tmpfs /tmp:rw,nosuid,nodev \
    --tmpfs /data:rw,nosuid,nodev,uid=10001,gid=10001,mode=0700 \
    --env ADMIN_USERNAME=ci-admin --env ADMIN_PASSWORD=ci-only-smoke-password \
    --env DB_PATH=/data/paperloom.sqlite3 "$image" >/dev/null

# No host port or persistent volume: inspect health and built frontend from inside.
docker exec -i "$app_container" python - <<'PY'
from html.parser import HTMLParser
import json
import time
import urllib.request

base = 'http://127.0.0.1:8091'
for attempt in range(30):
    try:
        with urllib.request.urlopen(base + '/api/v1/health', timeout=3) as response:
            assert response.status == 200 and json.load(response)['status'] == 'ok'
        break
    except (OSError, ValueError, AssertionError):
        if attempt == 29:
            raise
        time.sleep(2)

class Scripts(HTMLParser):
    assets = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script' and attrs.get('type') == 'module' and attrs.get('src'):
            self.assets.append(attrs['src'])

with urllib.request.urlopen(base + '/', timeout=3) as response:
    assert response.status == 200 and 'text/html' in response.headers['Content-Type']
    html = response.read().decode()
assert 'PaperLoom' in html and 'id="root"' in html
parser = Scripts()
parser.feed(html)
assert parser.assets, 'Built frontend entry script is missing'
for asset in parser.assets:
    assert asset.startswith('/assets/') and asset.endswith('.js'), 'Unexpected frontend entry'
    with urllib.request.urlopen(base + asset, timeout=3) as response:
        assert response.status == 200 and len(response.read()) > 0
print('Production image health/frontend smoke passed')
PY

printf 'Verified app image: %s\n' "$image"
