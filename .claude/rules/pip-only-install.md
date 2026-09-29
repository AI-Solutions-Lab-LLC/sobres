---
name: pip-only-install
status: active
---

# Rule: install with pip, and nothing else

`pip` is the only installer for this project. Build the environment with
`bash scripts/dev-env.sh` (a venv plus `pip install -e ".[dev]"`) and run tools from it
(`.venv/bin/python -m pytest`). Do not use `uv sync`, `uv run`, `uv pip`, `poetry`,
`pipenv`, `conda` or `pipx` to set up or run the repo, and do not commit or leave behind
a `uv.lock`.

Users install with `pip install sobres` and upgrade with `pip install --upgrade sobres`.
The release pipeline publishes to PyPI, so pip is the path every user takes.

## Why

A second installer builds a different environment than the one users get, so a green run
there proves less. `CLAUDE.md` already says to use `.venv` from `scripts/dev-env.sh`; this
makes the "pip only" part explicit.
