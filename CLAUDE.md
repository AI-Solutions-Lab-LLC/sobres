# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Read first

`openspec/project.md` — architecture, package layout, command surface, and the
milestone plan. Then the relevant change under `openspec/changes/`.

## This project is spec-driven

Behavior changes start with an OpenSpec change, not with code:

```
openspec/changes/<NNNN>-<slug>/
├── proposal.md    # outcome, why, what changes, non-goals, risks
├── design.md      # how, and what was rejected
├── tasks.md       # ~2h chunks, each naming the test that proves it
└── specs/<capability>/spec.md   # ADDED/MODIFIED/REMOVED Requirements + Scenarios
```

**The spec delta is the contract.** Every `#### Scenario:` gets a test. When
implementing, work the change's `tasks.md` in wave order and check boxes as you go.

Do not implement a behavior that has no scenario. Add the scenario first.

## One local session, one PR per spec

No PR size limit. A spec or large body of work is done and tested locally on one branch, then submitted as one PR (one `Closes #N` per issue). Sub-issues and OpenSpec tasks track the pieces. No mid-work CI waits. Stacks are opt-in. See `.claude/rules/one-pr-per-spec.md`.

## Daily scan reports

Every `sobres options scan-report` run from this repo is saved under `runs/options-scan-report/` (the Options Scanner and Position Tracker workbooks, each with its JSON) and committed and pushed. Rule: `.claude/rules/options-scan-report-storage.md`; the `options-scan-report` skill and the `scan-report-save.sh` hook carry it out.

## The one architectural rule

```
registry.py  One declaration per command (0001). CLI, API (0004) and UI derive from it.
cli/    Typer adapters — argv → data → core → render.    NO business logic.
api/    FastAPI adapters (0004).                          NO business logic.
        ^ logs and spans are emitted at this layer
core/   Pure, I/O-free math over frames and dataclasses.  NO network, NO disk,
                                                          NO logging, NO tracing.
data/   Providers + storage port → pandas objects.        NO math.
        storage/adapters/ is the only place a DB driver is imported.
```

Anything swappable sits behind a `Protocol` in our own namespace — data
providers, the storage backend, the solver — and its library types never appear
in a signature outside its adapter. Where more than one implementation is
plausible, a shared conformance suite defines the contract.

If you find yourself computing something in `cli/` or `api/`, it belongs in
`core/`. If you find yourself calling a provider or opening a connection from
`core/`, pass the frame in instead.

**Never write a Typer command by hand.** Every command is a registry
declaration — a pydantic parameter model, a typed result, a handler — and the
CLI is generated from it. From 0004 the HTTP route and the UI form come from
the same declaration, and a parity test fails the build if one is missing.
Cross-field rules (weights match tickers, `--portfolio` excludes `--tickers`)
are model validators, never handler code.

**Never read `os.environ` for a setting.** Declare it in `settings.py` — env
var, secret flag, how to obtain it, optional live validator — and `sobres init`,
`sobres doctor`, `sobres config`, and the 0004 settings page derive from that. A test
fails the build on an undeclared env var. **When you add a provider, a setting,
or a runtime dependency, register a doctor `Check` in the same change**; a
test asserts every setting and provider has one. Every failing doctor line
carries its fix.

**Tests are organized by what they prove** — `tests/core/` (known answers),
`tests/data/` (recorded fixtures, conformance), `tests/cli/`,
`tests/architecture/` (import and literal rules), `tests/invariants/` (every
registered command), `tests/network/` (marked). A math test never asserts
against a value the function itself produced. Architecture rules in this file
are enforced by `tests/architecture/`, not by review.

**Missing data has no default.** Callers choose `drop`, `ffill`, or `raise`.
Only provider gaps are fillable; market closures, pre-listing, and delisting
are not. Alignment records what it dropped. Survivorship bias is stated in
output, never silently accepted or claimed to be corrected.

## Storage is a port, not a database

Persistence goes through repository protocols in `data/storage/base.py`. The
SQLite adapter is one implementation; `SOBRES_DB_URL` selects it.

- **Never import a database driver outside `data/storage/adapters/`** — not
  `sqlite3`, not `sqlalchemy`. A test enforces this.
- **Phrase ports in domain terms** (observations, date ranges, portfolios), never
  as SQL execution. A SQL-shaped port makes switching a rewrite.
- Stay inside the SQLite / PostgreSQL / DuckDB intersection: portable column
  types, application-generated ids, explicit UTC timestamps, JSON as text. No
  backend-specific SQL in shared code — if something cannot be expressed
  portably, it becomes a named adapter method every adapter implements.
- **Add every new repository to the shared conformance suite.** That suite is
  what makes a second backend a new file rather than a project.
- SQLAlchemy Core sits below the protocols as the dialect layer. Not the ORM, and
  never visible to a call site.
- Migrations are forward-only and never edited after release; a correction is a
  new migration. One migration set, applied by the adapter, no branching on
  backend.
- One SQLite file holding everything is a property of the *default backend*, not
  of the system. Don't add a second store (a cache directory, a JSON sidecar, a
  pickle) — that would break it for no gain.
- `sobres cache clear` removes cached observations only. It must never touch
  user-authored rows.
- API keys and database URLs are secrets: config file at `0600`, never in the
  database, always redacted in output.
- sobres is local-first (0021): no cloud storage backend, no hosted sign-in, no
  deploy-to-cloud command. A setting a release removes goes in
  `RETIRED_SETTINGS` in `settings.py` with that version, so an old config file
  keeps working and `sobres doctor` names the key to unset.

## Logging and tracing

structlog always on (default WARNING); OpenTelemetry behind the `otel` extra,
no-op unless `OTEL_*` is set.

- **Logs go to stderr. Always.** stdout carries results only — `--format json`
  must stay a single parseable document at any log level.
- **Never import logging or tracing inside `core/`.** Instrumentation lives in
  the adapters, which observe the calls they make. A test enforces this.
- For a computation long enough to need intermediate visibility, add an
  **optional progress callback** to the core function and let the caller decide
  whether it becomes a log line, a span event, or a job update. With no callback,
  nothing changes.
- **Redact at the formatter, not at call sites.** Keys matching key/token/secret/
  password/authorization, and credentials inside URLs.
- An assumption that changes a number — fallback risk-free rate, repaired
  covariance matrix, shifted backtest start — logs at **WARNING**, not INFO.
  These are the lines that explain a surprising result.
- Observability may never change behavior: stdout is byte-identical across log
  levels and with tracing on or off, and that is a test.
- An unreachable exporter warns once and never fails a command.

## Currency

Treated like timezone: carried on every monetary series, converted once,
explicitly, never mixed silently.

- **Never multiply or divide by a rate at a call site.** Call
  `convert(amount, from_ccy, to_ccy, on=date)`. Direction lives in
  `CurrencyPair(base, quote)` — units of *quote* per one unit of *base*.
- **Converting returns is `(1 + r_local) * (1 + r_fx) - 1`**, never
  `r_local + r_fx`. The dropped cross term is the standard bug.
- Normalize sub-unit quotations (GBp, ZAc, ILA) in the data layer. This error is
  silent and off by 100×.
- Mixed currencies with no target raise `UsageError`. Never guess, never default
  to USD, never infer from an exchange suffix.
- Convert returns **before** estimating moments. Covariance does not transform
  by converting the statistic afterwards.
- A single-currency run must fetch no rates and match a no-conversion build.
- **Never forecast an exchange rate.** PPP is a valuation gap, not a signal, a
  target, or a convergence path — and every PPP output says so.

## Conventions

- **Python 3.11+**, `mypy --strict` clean, `ruff` for lint and format.
- **Typer + Rich.** Every data-emitting command supports `--format table|json|csv`.
- **Never a bare `252`.** Annualization constants come from
  `core/conventions.py::PERIODS_PER_YEAR`. A literal periods-per-year in a diff is a
  review finding.
- **No network in tests by default.** Provider payloads are recorded fixtures under
  `tests/fixtures/`. Live tests carry `@pytest.mark.network` and are excluded from CI.
- **Math is tested against known answers** — hand-computed fixtures, textbook
  examples, closed-form solutions — never against whatever the code happened to
  output.
- **Errors carry exit codes.** `1` internal, `2` usage, `3` config/credential,
  `4` provider, `5` insufficient data. Never surface a traceback for an anticipated
  failure; `--debug` is the escape hatch.
- **Docstrings cite the math.** Name the formula and a source.

## Non-negotiables

1. **Not investment advice.** Report-style table output carries the disclaimer
   footer. It is omitted from `json`/`csv` so it cannot corrupt parsing.
2. **Works with no API key.** yfinance and Ken French are keyless. A missing key
   produces an actionable exit-3 message, never a traceback.
3. **Reproducible.** Same inputs + same cache + same seed → identical output. Print
   the seed even when auto-generated.
4. **Honest by default.** Shrinkage on, transaction costs on, prediction intervals
   mandatory, alpha reported with its t-statistic. Defaults must not flatter results.
   This carries into the UI (0004) and the landing page (0006): in-sample results
   are labelled as such, and the page may not claim an unshipped capability.

## Reuse before rebuilding

Prior work in JJ's repos that these milestones draw on — check it before writing
new code (see the table in `openspec/project.md` for what to lift from each):
`fire-calculator`, `CompountInterestAPI`, `NewsWaveMetrics`, `jjutils`, `Econometrics`.

The pre-sobres R optimizer and `yfinance` puller this project supersedes were
removed from the tree once ported; they remain in git history under
`legacy_code/`. The allocation LP's formulation, reference table and known-answer
solution are recorded in `docs/allocation-lp-reference.md`, which is what
`tests/fixtures/r_reference/` derives from.

## Releasing

Releases are **version-gated pushes to `main`** — bump `__version__` in
`src/sobres/__about__.py`, add a `CHANGELOG.md` section for it, merge. The
pipeline re-runs the full CI gate on that commit and publishes to PyPI. A push
to `main` that does not change the version publishes nothing.

- The release workflow **calls** `ci.yml` rather than restating its steps. When
  adding a check, add it to `ci.yml` and the release inherits it.
- Publishing uses **organization API tokens**, not OIDC Trusted Publishing:
  `PYPI_PROD` for PyPI and `PYPI_TEST` for TestPyPI, both organization-level
  secrets. Never copy them to repository secrets, never print them, and never
  request `id-token: write` or claim PEP 740 attestations on a token upload.
  The declared version is the only gate: there is no arming variable, and a
  publish fires whenever `__about__.py` names a version the index does not have.
- Never make `pip-audit` soft-fail. An unfixable advisory gets a named
  `--ignore-vuln` with a written reason — see `docs/RELEASING.md`.
- The distribution, the import package, and the CLI are all `sobres`.
  `tests/test_packaging.py` pins this, and `tests/test_rebrand.py` fails on
  any residual old name.

## Development environment

**Install with pip only** (`.claude/rules/pip-only-install.md`): no `uv`, `poetry` or `conda`.

Every checkout and git worktree of this repo builds its own `.venv` with
`bash scripts/dev-env.sh` (idempotent; it prints the venv's `bin` directory). Run tests,
ruff and mypy from that environment (`.venv/bin/python -m pytest`), never from a global or
PATH interpreter. A global install of `sobres` or a different Click/Typer version gives
failures that are not in the code (the CLI/API parity tests differ on Click 8.1 versus 8.5).
The commit gate builds and uses the `.venv` for you.

## The commit gate

CI's lint, format and type checks run **before** a commit exists, twice over:

- `pre-commit install` (once per clone) wires `.pre-commit-config.yaml` into git:
  ruff check, ruff format, `mypy --strict`, actionlint and the hygiene hooks run on
  every `git commit`, from the project's own environment (`pip install -e ".[dev]"`).
- `.claude/settings.json` adds a Claude Code `PreToolUse` hook
  (`.claude/hooks/commit-gate.sh`): any `git commit` issued from a Bash tool call
  first runs `ruff check .`, `ruff format --check .`, `python -m mypy` and actionlint,
  and is blocked with the findings if any fails.

A red gate is never worked around: fix the finding (`ruff format .` fixes
formatting), then commit. `pre-commit run --all-files` runs the same gate by hand.
Run the test suite with `python -m pytest`; a bare `pytest` on PATH may belong to a
different interpreter. CI also runs on macOS and Windows: name the encoding on every
text-mode file read or write (`tests/architecture/test_encoding.py` enforces it), build
relative paths for comparison with `.as_posix()`, and mark POSIX-only tests (file modes,
`os.getuid`) with `skipif(sys.platform == "win32")`.

## When CI fails

Fix the failing test, not the whole suite:

1. Name the failure: `gh run view <run-id> --log-failed | grep FAILED` gives the node ids and
   the runner (`Test 3.12 on windows-latest`).
2. Reproduce just that test: `python -m pytest "tests/x.py::test_y"`. A failure that only
   happens on another OS (Windows from a Mac) runs there instead with
   `gh workflow run test-one.yml --ref <branch> -f tests="<node id>" -f os=windows-latest`.
3. Fix it, and re-run only that test until it is green.
4. Push, then re-run only what failed: `gh run rerun <run-id> --failed`. Never re-run the
   whole matrix to learn about one test.
5. The full suite runs once, as the PR's CI, before merge. A red required job is never merged
   or released around, and a platform skip needs a reason that names the platform difference.

## Commands

```bash
pip install -e ".[dev]"
pre-commit install                         # same checks CI runs
pytest -m "not network"                    # full suite, offline
pytest tests/core/test_optimize.py -k sharpe
ruff check . && ruff format --check . && mypy
python .github/scripts/check_release.py    # what would the next merge publish?
```
