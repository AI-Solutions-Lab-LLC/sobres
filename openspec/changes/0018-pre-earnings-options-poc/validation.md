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
market-data probes, empirical backtests and browser deployment were not run.
Later bounded access checks are recorded below; they do not complete application
integration gates. No performance or cloud deployment is claimed. The scenarios
remain specified contracts with planned proof locations, not implementations.

Source facts/pricing were checked against linked primary sources. The original
Word file was not committed; its estimates and unsupported percentage claims
were not treated as verified financial results. No subscription, cloud resource,
trade, or model promotion was created.

## Revision — 19 September 2026

SMS was removed from the change at the owner's request: no notification port,
outbox, consent/opt-out handling, provider callbacks, segment budget or messaging
cost line remain. Scenarios OP6–OP8 were removed and OP9 became OP6 (secret
privacy); Q9 was removed and Q10–Q12 became Q9–Q11. Re-run after the edit:
`openspec validate --all --strict` passed all 18 items,
`tests/architecture/test_scenarios.py` passed (2 tests) and `git diff --check`
was clean.

Same day, at the owner's request: deployment is specified as Terraform driven
from the terminal-only `deploy cloud-run check|plan|apply|destroy` commands with
`gcloud` CLI access diagnosed by doctor, Terraform practices are listed in
`hosting.md`, destroy runs through the same CLI with data resources protected,
secret values are added by the owner through `gcloud secrets`, and human-gated
tasks H0–H3 gate A2, B6 and D4. H0 establishes the complete credential inventory,
Google OAuth/OIDC allowlist, Secret Manager bindings and rotation runbook. H1
requires a Massive options key or documentation plus the Benzinga Earnings
entitlement so the initial adapters are based on the real provider contract and
the data is confirmed fit for options research. Scenarios OD9 and OH10–OH12 and Q12 were
added. The checks above were re-run with the same results. The scenario and
task counts above are the revised figures. Q12 was then answered by the owner:
Massive is the sole initial provider for H1; a second provider is deferred.

## Credential audit and authentication ADR — 19 September 2026

Added [credentials-and-integration.md](credentials-and-integration.md) with exact
GCP secret names, existing versus proposed setting mappings, GitHub metadata,
owner subscription/remediation tasks, rotation and local/protected CI contracts.
Massive options remain selected; earnings procurement is reopened for a cheaper
candidate under H1b. Optional Alpaca OPRA evaluation does not switch providers.

Authorized read-only probes used GCP secret values in memory without emitting
them. Alpaca paper account and indicative options requests returned 200; OPRA
returned 403. Massive stock bars and historical contract listing returned 200;
historical quotes for a discovered contract, snapshots and earnings returned 403,
with missing-entitlement diagnostics. FRED returned 400 with an invalid-key-format
diagnostic. These prove partial endpoint access only, not complete licensed
coverage or implemented adapter correctness. GitHub secret values cannot be read
through its secret metadata API and were not verified; the workflow-name mismatch
and pending CI wiring are documented. No subscriptions, keys or accounts changed.

Added a separate [proposed authentication ADR](../../../docs/adr/0001-managed-authentication.md)
for Google sign-in and the owner's selected passwordless email-link experience.
Its Firebase recommendation has not been integrated into OpenSpec's authentication
requirements; the owner requested a recommendation before that decision.

Checks for this revision:

- OpenSpec 1.13.0: strict validation of 0018 passes; all 18 changes pass, with
  the existing 0014/0015 archive advisories above.
- Scenario inventory: **46 scenarios, 44 unchecked implementation tasks and 6
  unchecked owner tasks**. New OD10–OD11/OH13 have future proof locations only.
- `uv run --no-project --isolated --python 3.12 --with pytest --with . python -m
  pytest tests/architecture/test_scenarios.py -q`: **2 passed**, expected warning
  for 109 proposed scenarios repository-wide without implementation tests.
- Markdown relative-link check and `git diff --check`: pass.
- System Python initially lacked pytest (and requests for a disposable audit
  script). Scenario checks ran in the isolated uv environment; live probes used
  the standard library. No project Python file was edited.

Full coverage/build/type/browser/deployment suites were not repeated for these
Markdown-only changes. Live service tests and Firebase integration are planned,
not implemented by this commit.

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
