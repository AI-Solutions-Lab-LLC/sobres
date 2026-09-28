# Planning validation — 18 September 2026

Base: `60f123a6f79ab2a2b803525c91ed93eaa3c47a3c` (`origin/main`).
Work isolated in `/tmp/sobres-options-spec`, branch
`spec/0018-pre-earnings-options-poc`. The original checkout and its four unrelated
release edits were preserved. This change modifies Markdown only.

## Executed checks

| Check | Result |
|---|---|
| Word source extraction / SHA-256 | Read paragraphs and table cells; source fingerprint recorded in `source-analysis.md` |
| `OPENSPEC_TELEMETRY=0 openspec validate 0018-pre-earnings-options-poc --strict --no-interactive` | Pass, OpenSpec 1.13.0 |
| `OPENSPEC_TELEMETRY=0 openspec validate --all --strict --no-interactive` | 18 passed, 0 failed; inherited archive advisories in 0014/0015 because accepted spec targets do not yet exist |
| Relative Markdown links / scenario/task inventory | No broken local links; 43 new scenarios, 37 unchecked implementation tasks and 3 human-gated tasks |
| `python -m pytest tests/architecture/test_scenarios.py -q` | 2 passed; expected warning for 105 proposed scenarios across the repository lacking implementation tests |
| `ruff check .` / `ruff format --check .` | Pass; 196 Python files already formatted, none changed |
| `python -m mypy` in fresh Python 3.12 dev environment | Pass, 89 source files |
| `actionlint` | Pass; locally cached source-build version `v0.0.0-20250119115933-03d0035246f3+dirty`, not a claimed CI-version match |
| `git diff --check` | Pass |

Environment: macOS arm64; final check venv `/tmp/sobres-options-spec-ci`, CPython
3.12.13, `uv pip install -e '.[dev]'`, mypy 2.3.1, Ruff 0.16.8, pytest 9.1.1,
pandas 3.0.6, pandas-stubs 3.0.5.260914. This uses the repository's declared
dependency ranges and matches CI's Python 3.12 type-check job.

An initial check in the machine's older Python 3.11/mypy 1.20 environment reported
seven pandas slice-index type errors in unchanged files. Matching pandas 2.3
stubs in a temporary environment and changing the target alone did not resolve
them. The clean Python 3.12/current-dev environment passed without source edits
or ignored errors. The user's installed environment was not modified.

## Verification limits

At initial validation, the full application coverage suite, builds, live
market-data probes, empirical backtests and browser journeys were not run.
Later bounded access checks are recorded below; they do not complete application
integration gates. No performance is claimed. The scenarios
remain specified contracts with planned proof locations, not implementations.

Source facts/pricing were checked against linked primary sources. The original
Word file was not committed; its estimates and unsupported percentage claims
were not treated as verified financial results. No subscription, trade, or
model promotion was created.

## Revision — 19 September 2026

SMS was removed from the change at the owner's request: no notification port,
outbox, consent/opt-out handling, provider callbacks, segment budget or messaging
cost line remain. Scenarios OP6–OP8 were removed and OP9 became OP6 (secret
privacy); Q9 was removed and Q10–Q12 became Q9–Q11. Re-run after the edit:
`openspec validate --all --strict` passed all 18 items,
`tests/architecture/test_scenarios.py` passed (2 tests) and `git diff --check`
was clean.

Same day, at the owner's request: H1 requires a Massive options key or
documentation plus the Benzinga Earnings entitlement so the initial adapters are
based on the real provider contract. Scenario OD9 and Q12 were added. Q12 was
then answered by the owner: Massive is the sole initial provider. The
deployment scenarios and tasks added in this revision were removed on 28
September 2026 (see below).

## Credential audit and authentication ADR — 19 September 2026

Added [credentials-and-integration.md](credentials-and-integration.md) with the
setting mappings, owner subscription tasks and the local verification contract.
Authorized read-only probes held the stored key values in memory without
emitting them. Alpaca paper account and indicative options requests returned
200; OPRA returned 403. Massive stock bars and historical contract listing
returned 200; historical quotes for a discovered contract, snapshots and
earnings returned 403, with missing-entitlement diagnostics. FRED returned 400
with an invalid-key-format diagnostic. These prove partial endpoint access only,
not complete licensed coverage or implemented adapter correctness.

Checks for this revision:

- OpenSpec 1.13.0: strict validation of 0018 passes; all 18 changes pass, with
  the existing 0014/0015 archive advisories above.
- Scenario inventory: **46 scenarios, 44 unchecked implementation tasks and 6
  unchecked owner tasks**. New OD10–OD11 have future proof locations only.
- `uv run --no-project --isolated --python 3.12 --with pytest --with . python -m
  pytest tests/architecture/test_scenarios.py -q`: **2 passed**, expected warning
  for 109 proposed scenarios repository-wide without implementation tests.
- Markdown relative-link check and `git diff --check`: pass.
- System Python initially lacked pytest (and requests for a disposable audit
  script). Scenario checks ran in the isolated uv environment; live probes used
  the standard library. No project Python file was edited.

Full coverage/build/type/browser suites were not repeated for these
Markdown-only changes. Live service tests are planned, not implemented by this
commit.

## Repeat the planning checks

```bash
OPENSPEC_TELEMETRY=0 openspec validate 0018-pre-earnings-options-poc --strict --no-interactive
OPENSPEC_TELEMETRY=0 openspec validate --all --strict --no-interactive
python -m pytest tests/architecture/test_scenarios.py -q
ruff check .
ruff format --check .
python -m mypy
git diff --check
```

Use a fresh Python 3.12 environment installed with `.[dev]` for the Python checks.

## Revision — 20 September 2026: Sharon's decisions folded in

Branch `claude/iv-ramp-backtester-planning-glhz6o`, fast-forwarded from
`spec/0018-pre-earnings-options-poc` at `b7e38c2` (PR #70). Markdown only.

What changed: the baseline is now `iv-ramp-long-call-v1` (long calls, not the
straddle); entry day, exit day, stop, target, expiry rule and spread threshold
are a pre-registered sweep; the 50k/reserve/cohort sizing is replaced by an
explicit sleeve with a 5–10% per-name cap; the universe is $5B–$200B technology
plus an owner-recorded diversifier sector; ramp history uses three prior events
inside a study window starting 20 January 2025; promotion gates are replaced by
a versioned score with a held-out calibration table and an owner-recorded
threshold; every event's P&L is attributed to its Greeks. `questions.md` now
records S1–S14 and the open Q13–Q17; `contradictions.md` is new and lists C1–C12
with the resolution each spec assumes. New scenarios EO9–EO16, OB9–OB12,
OD12–OD13; EO1, EO4, EO6, EO7, OB1, OB3, OB6, OD4, OD5, OP1 and the requirement
texts around them were rewritten. Counts: **60 scenarios, 48 unchecked
implementation tasks, 7 owner tasks (H0–H4)**.

Checks in this container (Debian, CPython 3.12, `pip install -e ".[dev]"`):

| Check | Result |
|---|---|
| `OPENSPEC_TELEMETRY=0 npx -y @fission-ai/openspec@1.13.0 validate --all --strict --no-interactive` | 18 passed, 0 failed; the inherited 0014/0015 archive advisories only |
| `python -m pytest tests/architecture/test_scenarios.py -q` | 2 passed; expected warning for 123 proposed scenarios repository-wide without tests |
| Relative Markdown links across the change and `openspec/project.md` | none broken |
| `git diff --check` | clean |
| Known answers in EO6, EO12, EO14, EO15, OB1, OB9 | recomputed by hand while writing them |

Not run: the full coverage suite, builds and browser journeys,
because no Python or frontend file changed. No vendor endpoint was probed in
this revision; the credential status is quoted from the 19 September audit and
from the absence of any vendor variable in this session's environment. No
subscription, trade or model promotion was created.

## Revision — 20 September 2026, later: parity and docs

At JJ's direction: the CLI stays primary with a parity requirement against the
UI, and the home page roadmap and `docs/INSTALLATION.md` describe the planned
paths as planned (OP7–OP8). The SEC filings work is its own change,
`0019-sec-filings-intelligence`, linked from the score design here (S12) as the
source of future pre-registered components.

Checks re-run as in the entry above; the strict validator, the scenario test, the
site source test, the link check and `git diff --check` are recorded in the PR.

## Revision — 28 September 2026: local CLI first, no cloud

At the owner's direction (#113, #114): every cloud dependency left 0018.
`hosting.md` and the `options-hosting` spec delta were deleted, Wave D and task
A2b were dropped, and publication is local (Parquet/JSON artifacts under the
user data directory, pointers in SQLite, CLI first, the local UI optional).
The shipped cloud code is removed by change 0021 in 2.0.0; the proposal's
single out-of-scope section records that. The data vendor is decided (Massive
Options Advanced plus the Benzinga Earnings add-on, $298/month) and Q14–Q18
became CLI parameters with documented defaults (design 6.2). New scenarios
EO21–EO23 and OB13; EO10, EO16, OB12, OD11, OP1, OP2, OP4–OP8 and the
requirement texts around them were rewritten. Counts: **57 scenarios across 4
spec deltas; 36 unchecked and 3 checked (A1) implementation tasks; owner tasks
H1, H1a, H1b and H4 resolved, H3 open**.

| Check | Result |
|---|---|
| `openspec validate 0018-pre-earnings-options-poc --strict` | `Change '0018-pre-earnings-options-poc' is valid` |
| Cloud-term grep over the change folder | matches only inside the proposal's out-of-scope section |
| References to `hosting.md`, `options-hosting` or `OH` scenario IDs | only inside the same section |
