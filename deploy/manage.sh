#!/bin/sh
# Keep maintenance entry points beside the production Compose configuration.
set -eu
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$script_dir/manage_release.py" "$@"
