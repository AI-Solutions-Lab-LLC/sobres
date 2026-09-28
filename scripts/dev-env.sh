#!/usr/bin/env bash
# Create (or refresh) this checkout's own dev environment at ./.venv and print its bin dir.
# Every checkout and git worktree gets its own, so tests and the commit gate never import a
# stale installed `sobres` or whatever interpreter happens to be on PATH.
#
# Idempotent: the editable install is redone only when pyproject.toml or the version file
# (src/sobres/__about__.py, which feeds the installed metadata) changed since the last run.
set -euo pipefail
root=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
cd "$root"
venv="$root/.venv"
stamp="$venv/.dev-env-stamp"
python_bin=${SOBRES_DEV_PYTHON:-python3}
if [ ! -x "$venv/bin/python" ]; then
  "$python_bin" -m venv "$venv" >&2
  rm -f "$stamp"
fi
if [ ! -f "$stamp" ] || [ pyproject.toml -nt "$stamp" ] || [ src/sobres/__about__.py -nt "$stamp" ]; then
  "$venv/bin/python" -m pip install -q --disable-pip-version-check -e ".[dev]" >&2
  touch "$stamp"
fi
printf '%s\n' "$venv/bin"
