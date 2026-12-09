# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Releases are cut by bumping `src/sobres/__about__.py` and adding a section
here — the release pipeline refuses to publish a version this file does not
describe. See [docs/RELEASING.md](docs/RELEASING.md).

## [Unreleased]

Every order type the broker accepts ([0032](openspec/changes/0032-alpaca-order-types/), #205).

### Added

- README rewritten value first: why it matters, what you can do with it, then setup (#216).
- `trade order <SYMBOL>`: one order for a stock, ETF or single-leg option (OCC symbol), with
  `--type` market, limit, stop, stop_limit or trailing_stop; `--order-class` simple, bracket,
  oco or oto (`--take-profit`, `--stop-loss`, `--stop-loss-limit`); `--time-in-force` day,
  gtc, opg, cls, ioc or fok; `--extended-hours`; `--qty` or `--notional`; `--client-order-id`.
  `--type` defaults to `limit`, so a market order has to be asked for by name. Previewed and
  confirmed like `trade close`; paper by default, live gated as before.
- `trade open-orders`, `trade replace <id>` and `trade cancel <id>`, taking a Sobres or a broker
  order id. Replaced and new orders are recorded, so `trade orders` and `trade status` see them.
- `trade preview`/`trade execute --type limit --limit-offset-bps N` (each limit N basis points
  through its quote, rounded away from the market to the tick) and
  `trade close --type limit --limit-price P`. Market stays their default.
- The broker's published order rules are model validators (`core/orders.py`): a combination it
  would refuse exits 2 before any request, listing every problem.

## [2.8.0] - 2026-10-15

The max in-the-money call ([0031](openspec/changes/0031-max-itm-call-strategy/), #199): one rule
set for the daily report (that day's buy list, bought at its close), the 12:00 and 15:00 ET exit
checks, and the backtest. Upgrading migrates the
database to schema 7 (two nullable columns on paper positions) on first use, with a backup.

### Changed

- `options scan-report` is that day's buy list: its timing is unchanged (BO 11 sessions before
  the release, AC 10), and its candidates are bought at the run date's close. The header says
  so, and JSON `buy` carries the entry decision (`candidate`, or `excluded`, `no_quote`,
  `spread_wide`, `no_projected_profit`) with the entry price, take-profit and stop.
- `options scan-report` defaults to `--index nyse-nasdaq` (every common stock with a primary
  NYSE or NASDAQ listing, from a bundled, dated snapshot) and no market-cap band; `--cap-min`
  and `--cap-max` still narrow it. Pass `--index nasdaq100 --cap-min 5e9 --cap-max 200e9` for
  the 2.7.0 universe.
- A bracket call quoted more than $0.05 wide adds `Spread Wide: <group>` to Exclude Reason; it
  blanks nothing. JSON `buy` names the max in-the-money call (always the Largest ITM), its
  target price, the gate failures and whether the row is an entry candidate.

### Added

- `sobres options check --at 12:00|15:00`: hold or exit each open `max-itm-call` paper position
  at a take-profit of 75% of the projected profit, a 30% stop, or 15:00 ET on `S-1`. Each row
  shows its quote's age; quotes more than 15 minutes old are labelled `stale`. It never records
  anything or sends an order.
- `options position record --strategy max-itm-call|none --target-price`: saves the strategy
  and the target price, computed by default as the report did.
- `sobres options liquid-universe --out DIR`: today's names whose Largest ITM and Smallest OTM
  calls on the reference monthly expiry quote within $0.05, written to `DIR/<date>.json`, with
  a request budget and a resumable checkpoint.
- The `max-itm-call` backtest kind and `strategies/max-itm-call-v1.toml`. `backtest run
  --universe-file` (required for it) tests only the file's names, and the report says first
  that the universe was chosen by today's spreads. Trades enter at the report close's mid; exit
  marks are the NBBO mid at 12:00 and 15:00 ET, else the last trade, or the daily close when the
  source has no intraday quotes (labelled `daily_close`). Each trade buys the fewest
  contracts whose premium is at least $1,000, and the report adds the dollar results of the
  sized trades.
- The options port's `quote_at` (an intraday NBBO, else the last trade) with an `intraday`
  capability; Massive reads the quotes and trades endpoints. `sobres doctor` adds an
  `options intraday` entitlement line and an `nyse-nasdaq snapshot` age line.

## [2.7.0] - 2026-10-13

The daily files are Excel workbooks that look like the owner's templates, and a new Position
Tracker lists the open paper positions. Upgrading migrates the database to schema 6 (three
nullable columns on paper positions) on first use, with a backup.

### Changed

- `options scan-report --out DIR` writes `<run date> - Options Scanner.xlsx` from the owner's
  Options Scanner template ([0029](openspec/changes/0029-excel-template-exports/), #190) instead
  of `<run date>-options-scan-report.csv`. The workbook keeps the template's widths, colors,
  shading, borders, merged group labels, number formats, hidden gridlines and 75% zoom. Cells
  hold numbers and dates, unrounded, with IV shown as a percentage and Market Cap in dollars
  shown in millions; rows past the template's 48 formatted ones copy the first data row's style.
  The same rows and run date give byte-identical files. `--format csv` on stdout is unchanged;
  a script that read the CSV file uses it instead.

### Added

- `sobres options position tracker [--as-of] [--out] [--overwrite]`: the paper positions open on
  the run date, in the owner's Position Tracker template (`<run date> - Position Tracker.xlsx`),
  with the purchase price, IV at purchase, target IV, and the run date's closing mid and its IV.
  A value it cannot fill is an empty cell with its reason in `Notes`.
- `options position record` computes and saves IV at purchase (the entry price inverted at the
  entry session) and target IV (plus the median ramp of the last three earnings); a failure
  saves the reason and never blocks recording. `position list` shows both. Positions recorded
  before 2.7.0 have them computed by the tracker and labelled `computed`, never written back.
- `openpyxl` is a base dependency, confined to `sobres/cli/excel.py` by an architecture test, and
  `sobres doctor` has an `excel-templates` line that opens both bundled templates.
- The `options-scan-report` skill verifies the `.xlsx` (header cells and row count) and also
  writes the Position Tracker. It never sends email: the owner attaches the files by hand.

## [2.6.0] - 2026-10-08

A backtesting kit for named strategies, and an options universe open to every sector.
Upgrading migrates the database to schema 5 (four new tables) on first use, with a backup.

### Added

- `sobres backtest` ([0030](openspec/changes/0030-backtesting-harness/), #192): `strategy add|list|show|retire`,
  `run`, `holdout`, `sample-size`, `report`, `runs`, `trades`. A strategy is a TOML file with a
  name, a description and up to ten parameters; it is stored in `backtesting_strategies` with
  its text, sha256 and `param_N_name` / `param_N_value` columns before any run. Runs replay
  past earnings events deterministically through a point-in-time view (a read after the
  decision close raises), fill strictly after the cutoff, hold the last two seasons out of any
  search and open them once. Reports are markdown: mean, sd, p5 / p25 / p50 / p75 / p95 of
  return on debit with block-bootstrap intervals and a one-sided p-value, Wilson win rate,
  expected profit, CVaR, drawdown, season and one-year outcome quantiles, the sample size
  needed for a 2%, 5% and 10% edge with the within-season design effect, and for a search
  White's reality check, the deflated Sharpe ratio and the probability of backtest overfitting.
- `bracket-call` (the 0028 scan-report trade) and `buy-and-hold` built-in strategy kinds, with
  `strategies/bracket-call-v1.toml` as the current strategy.
- Grid, seeded random and Optuna TPE search; Optuna is the new `backtest` extra
  (`pip install "sobres[backtest]"`), listed by `sobres doctor`.
- Close quotes from the options provider are cached in the database (#179): a rerun or a
  search reads them back instead of requesting them again. `sobres cache clear` removes them.
- The `backtest` Claude Code skill (`.claude/skills/backtest/SKILL.md`).

### Changed

- The options universe admits every GICS sector by default (`options universe`, `scan`,
  `backtest`, `sweep`, `score`, `publish`, `scan-report`). `--sectors` filters it.
  `--diversifier-sector` and `scan-report --all-sectors` still parse but change nothing and
  log a deprecation warning. `options hedge-sector` stays as a report and no longer gates
  the universe. Pass `--sectors "Information Technology"` for the old universe.

## [2.5.0] - 2026-10-08

A daily pre-earnings sheet: `options scan-report` writes one CSV per trading day in the owners'
layout, with the bracketing calls priced today and projected to the last close before the print.
Upgrading from 2.4.0 needs no action and changes no existing command.

### Added

- `sobres options scan-report` ([0028](openspec/changes/0028-daily-earnings-report/), #187, #189).
  Each company in the universe appears on exactly one report: the one run 11 NYSE sessions
  before its reaction session (BO on D: 11 sessions before D; AC on D: 10 sessions before D).
  Per company: Largest ITM and Smallest OTM calls (ATM only on an exact strike) on the earliest
  expiry 10 or more sessions after the release, the closing mid, the Black-Scholes IV of that
  mid, a target IV adding the median IV ramp of the name's last three earnings, and a
  Black-Scholes target price at the last close before the release, Act/252, with the
  risk-free proxy converted to continuous compounding. Names with too little history, an
  ex-dividend date before expiry, unreadable dividend data, no expiry or a provider failure keep
  their first five columns and say why in `Exclude Reason`.
- Rows are ranked by projected return, Target Call Price / Call Price - 1 of the best call (the flat-spot scenario, not a probability of profit), with unranked rows last; JSON carries `projected_return` per call and `best_projected_return` per row.
- `--all-sectors` (with `--index all`, `--no-cap-ceiling` and a low `--cap-min`) builds the sheet for every US-listed name on the earnings calendar; the default stays the 0018 universe.
- `--out DIR` writes `<run date>-options-scan-report.csv` in the two-row header layout of the
  owners' `Book1.csv`, atomically, and never replaces a day's file without `--overwrite`. An
  empty day writes the headers only. `--format csv` on stdout is a flat single-header table.
- A Black-Scholes call pricer and IV inversion (`core/options/pricing.py`) that refuses a
  contract with a dividend before expiry (`unsupported_exercise`), and an `after_10bd` expiry rule.
- Ex-dividend dates through a new `DividendSource` port with a keyless yfinance adapter
  (history plus the declared next date, cached for a day), and a `yfinance dividends` doctor line.
- A Claude Code project skill, `.claude/skills/options-scan-report/SKILL.md`, that runs the
  report, verifies the file and summarizes the exclusions. It never trades or changes settings.
- `docs/INSTALLATION.md` documents the file layout and a daily local schedule on macOS
  (launchd), Linux (cron) and Windows (Task Scheduler).

### Fixed

- On Python 3.14, list options such as `--tickers ADP FTNT` take several values again; the optional-type check compared `str(origin)`, which 3.14 changed (#182).
- A name an options run skips after a provider error now carries the error text in the result note and logs an `options.name_skipped` warning, instead of only `provider_error` (#180).
- `options scan`, `publish`, `backtest`, `sweep`, `ramp` and `iv` print an `options: N% (...)` line to stderr at the first step and about every 10% when run interactively, so an hour-long event collection no longer looks hung (#177).

## [2.4.0] - 2026-10-03

Options runs survive Yahoo and Massive timeouts, and the universe starts from the Nasdaq-100.
Upgrading from 2.3.0 needs no action. A run that relied on names outside the Nasdaq-100 passes
`--index sp500` or `--index all`.

### Changed

- The options universe starts from an index ([0027](openspec/changes/0027-timeouts-and-index-universe/), #173).
  `options universe`, `scan`, `backtest`, `sweep` and `score` take `--index nasdaq100|sp500|all`,
  default `nasdaq100`. The members are sent to the earnings calendar as its ticker filter and
  applied before any Yahoo lookup, so a default run reads about 100 names instead of every name
  on the calendar. `all` keeps the 2.3.0 behavior; `--tickers` is not narrowed. The constituents
  ship in the package (Nasdaq-100: 101, S&P 500: 503, as of 2026-10-03, from Wikipedia's
  constituent tables) and their date is printed with each result.
  `scripts/refresh_index_constituents.py` rewrites them.
- Yahoo fundamentals are cached for 7 days (#173). A repeat `options universe` or `scan` asks
  Yahoo only for names it has not resolved this week. `--refresh` reads through;
  `sobres cache clear` removes them.

### Fixed

- Timeouts are retried like a 429 ([0027](openspec/changes/0027-timeouts-and-index-universe/), #171).
  A curl error 28 or curl_cffi `Timeout` from yfinance and an httpx `ReadTimeout` or
  `ConnectTimeout` from Massive (and the keyless providers) now get the 1, 2, 4, 8 second
  backoff instead of failing on the first attempt. The yfinance history read times out after
  30 seconds.
- One name's provider failure no longer ends an options run (#171). `scan`, `backtest`, `sweep`,
  `score` and `universe` skip the name, list it as `skipped` with `rate_limited` or
  `provider_error`, and finish. The run exits 4 only when every name failed.
- The yfinance throttle check no longer matches a bare "429" inside a request id or a price.
- The exhausted-retry message says Yahoo throttled or stalled the request and what to do: wait
  15 to 60 minutes, narrow with `--index` or `--tickers`.

## [2.3.0] - 2026-10-01

The options universe is US-listed only. Upgrading from 2.2.1 needs no action; a run that relied on an OTC or foreign name passes `--market any`.

### Changed

- The options universe admits US-listed names only ([0026](openspec/changes/0026-us-listed-universe/), #170).
  `options universe`, `scan`, `backtest`, `sweep` and `score` keep a name only when its primary
  listing is Nasdaq, NYSE, NYSE American, NYSE Arca or Cboe BZX. OTC and foreign listings are
  excluded as `not_us_listed`, a name with no venue as `listing_unknown`, and both are counted in
  `coverage`. The venue comes from the same yfinance fundamentals read that supplies market cap and
  sector, so no extra request is spent. `--market any` restores the previous behavior.
  `options universe` shows an `exchange` column.

## [2.2.1] - 2026-09-30

`options scan` works on a live Massive key. Upgrading from 2.2.0 needs no action.

### Fixed

- Options close quotes cost one Massive request per contract ([0025](openspec/changes/0025-bounded-massive-options-reads/), #167).
  The adapter used to follow the quotes endpoint's `next_url` to older quotes, so every contract
  spent 20 requests from `options_request_budget` and then failed with
  `options quotes stopped after 20 rows over 20 pages`.
- Options contract reads are bounded by expiry and strike (#167). `scan`, `backtest`, `sweep` and
  `score` read calls expiring from the day after the release through 59 days past it, with strikes
  within 30% of the event's closes. `iv` reads each month's chain the same way. Massive receives the
  bounds as `expiration_date.gte/lte` and `strike_price.gte/lte`, so large-cap chains no longer
  fail with `options contracts stopped after 20,000 rows over 20 pages`. The guard, if it still
  trips, names the underlying, the date and the bounds it sent.

### Changed

- `OptionsDataSource.contracts()` takes optional keyword-only `expiry_from`, `expiry_to`,
  `strike_min` and `strike_max` bounds (inclusive). Existing calls without them behave as before.
- CI runs on pull requests only. A merge to `main` runs no tests: the release no longer re-runs CI, CodeQL no longer runs on push, and the landing-page Lighthouse audit runs on pull requests only. The Docker Hub push is optional and off unless the repository variable `PUBLISH_DOCKER` is `true` (#165).

## [2.2.0] - 2026-09-29

Provider rate limiting and a narrower earnings calendar fetch. Upgrading from 2.1.0 needs no
action; the two new settings have defaults.

### Added

- One retry and pacing policy for every data provider ([0022](openspec/changes/0022-provider-rate-limit-and-pacing/), #160).
  A 429 or 5xx from Massive, FRED, ECB, Ken French or World Bank, and the yfinance rate-limit error,
  is retried up to five times with waits of 1, 2, 4 and 8 seconds (full jitter, `Retry-After` honored).
  yfinance calls are paced 500 ms apart. Every wait logs a `provider.retry` warning.
- `options universe` no longer stops when Yahoo refuses one name: the row shows `rate_limited`, the
  header counts the refused names, and the command exits 4 only when nothing resolved.
- Settings `provider_retry_attempts` (default 5) and `yfinance_min_interval_ms` (default 500), and a
  `retry-policy` line in `sobres doctor` that prints the schedule.

- `options scan` asks the earnings calendar narrow questions ([0023](openspec/changes/0023-earnings-calendar-filters-and-scan-window/), #161).
  The calendar port takes a `tickers` filter and the Massive adapter sends it as `ticker.any_of`
  (50 names a request, 10,000 rows a page, sorted by date). `scan` reads the forward window first,
  resolves the universe, then fetches history for the admitted names only. This fixes
  `earnings calendar has more than 20 pages` on a full-market scan.
- `scan --horizon-days` (8 to 60) and `--from`/`--to` set the forward window. The header prints both
  windows and the saved run records `scan_from`, `scan_to`, `scan_window_how`, `history_from` and
  `history_names`.
- When the page guard still trips, the error names the rows and pages fetched, the window, whether a
  ticker filter was sent, and the flags that narrow it.

### Changed

- The default scan horizon is 28 days, down from 45, and `options universe --window-days` is 28,
  down from 90. Nothing released later than 27 days out can enter on the next session (a T-15 entry
  is 21 days out in an ordinary stretch and up to 27 around holidays), so those rows were fetched and
  then hidden. `--horizon-days 45` restores the old width.
- Massive now retries HTTP 500, 502, 503 and 504 as well as 429, and up to five attempts in all
  (was three attempts on 429 only). Each attempt still spends the request budget.

## [2.1.0] - 2026-09-29

The pre-earnings options research ([0018](openspec/changes/0018-pre-earnings-options-poc/)):
`sobres options ...` runs end to end from the CLI and the local UI on your machine. It is
research, not investment advice, and it has not been run on real vendor history yet; that
needs the Massive subscriptions (see `docs/INSTALLATION.md`). Options data import needs the
new `parquet` extra: `pip install 'sobres[parquet]'` (or `sobres[all]`). Upgrading from 2.0.0
needs no action; the local database migrates to schema version 4 on first use.

### Added

- Documentation for the options research (0018 docs, #92): the home page lists it under "What
  ships today" and drops it from the roadmap, `docs/INSTALLATION.md` covers the options commands,
  data plans and settings, a relative-link check runs over the docs, and 0018 is marked
  implemented except B6 (the real-history run, blocked by the Massive subscriptions). Tests now
  cover scenarios OD1 and EO3 by name.
- Local publication for the options research (0018 C3, #128): `options publish` writes each
  candidate's evidence to a checksummed JSON artifact and only then moves the recommendation
  pointer, keeps every revision, and invalidates rows that lose eligibility. `options evaluate`
  records a stated held-out rule as `passed` evidence so `options promote` can succeed, and
  `options promote --rollback` returns to a previously promoted version; both pin the evidence
  in an artifact on the model event. Credentials are stripped from every artifact. All four
  commands run only from a terminal.
- Options and earnings data ports (`OptionsDataSource`, `EarningsCalendarSource`) with
  capability declarations and a shared conformance suite (0018, #116).
- Licensed CSV quote import with idempotent content hashes and line-level quality errors,
  stored as immutable local Parquet artifacts with checksums; needs the new `parquet`
  extra (`pip install 'sobres[parquet]'`), the base install is unchanged (0018, #118).
- Settings `SOBRES_OPTIONS_PROVIDER`, `SOBRES_EARNINGS_PROVIDER`,
  `SOBRES_OPTIONS_STUDY_START` and `SOBRES_OPTIONS_REQUEST_BUDGET`, with an
  `options-config` doctor check.
- Massive options and Benzinga earnings adapters behind those ports, with synthetic
  fixtures, a `setting-live:massive_entitlements` doctor check that reports each dataset
  the key can and cannot read, and `pytest -m network` probes (0018, #117).
- Earnings event versions stored as immutable Parquet artifacts, an as-of join that
  excludes unconfirmed or not-yet-known events with counted reasons, and immutable input
  manifests that pin artifact checksums, the revision cutoff and calendar and
  normalization versions (0018, #119).
- Options features: 30-day constant-maturity ATM IV by total-variance interpolation, IV rank
  and percentile with explicit unavailability, an American-aware IV solver protocol with
  failure modes, ramp history over the last three in-window events, and trend, ATR, 52-week,
  VIX and historical-vol overlays that are unavailable rather than zero (0018, #120).
- Strategy math for `iv-ramp-long-call-v1`: contract selection by expiry rule and nearest 0.50
  delta with a `delta_unavailable` ATM fallback, entry gates with reason codes and counts
  (universe, spread, ramp history, macro veto, contract quality), close-evaluated stops,
  targets and `iv_no_expansion` with overshoot, and a lookahead perturbation test (0018, #121).
- Equal-unit event ledger (ask in, bid out, commissions, midpoint and half-spread stress),
  Greeks attribution with a vega-share summary, a paper portfolio layer (explicit sleeve,
  per-name cap refused above 10%, whole contracts, drawdown on bids, unresolved exits with
  adverse bounds) and optional fractional Kelly sizing that can only reduce size (0018, #122).
- Purged chronological season splits with embargo, trial manifests, a seeded block bootstrap
  and the pre-registered 192-cell sweep with a max-statistic p-value (`--exploration` runs are
  labelled and refused as evidence), regime-window handling, score version 1 with a held-out
  calibration table and a ridge challenger fit inside purged training folds, and evidence
  reports that read research/inconclusive while any condition fails (0018, #123).
- Diversifier-sector report ranking sector ETFs by rolling beta and correlation to a technology
  proxy on `core.risk.beta` (a sector is called a hedge only if its measured beta is negative),
  and a straddle variant on the same events for the vega-only comparison (0018, #124).
- Operational storage for the options research (schema version 4): strategy and score
  versions, owner promotion and rollback with one model-change event each, per-score-version
  thresholds, recommendation revisions behind an atomic current pointer, paper positions the
  user closes themselves, and job leases. `cache clear` never touches them (0018, #125).
- `sobres options universe|calendar|iv|ramp|hedge-sector|scan|backtest|sweep|score`: the
  pre-earnings long-call research commands, declared once in the registry (CLI, API and UI
  forms derive from it), `backtest`, `sweep` and `score` as jobs. Typed parameters with their
  defaults and reasons in `--help`: sleeve 0.05 of $100,000 (refused above 0.25 without
  `--allow-large-sleeve`), per-name cap 0.05 (refused above 0.10), `current-regime` training
  from 2025-01-20, diversifier sector none, threshold 0.60 marked uncalibrated until a
  held-out calibration table exists, `fixed-cap` sizing. Every result prints those values and
  a research label; `sweep` and `score` save strategy and score versions, `calendar` stores an
  event artifact, and `scan` rows are indicative, never fills (0018, #126).
- `sobres options recommendations|models|promote|threshold set|position record|list|close`
  (0018, #127): owner actions and the views over them. `promote` and `threshold set` are
  terminal-only (refused over HTTP, no form in the local UI) and record actor and reason.
  Nothing is labelled actionable until a threshold is recorded against a calibrated score
  version. Paper positions are marked by hand and stay open, and keep using capacity, past
  their exit deadline. The local UI gains an Options page over the same commands.

## [2.0.0] - 2026-09-28

sobres is local-first ([0021](openspec/changes/0021-local-first/), #113, #114).
It runs on your machine: a SQLite database in your user data directory and API
keys in a `0600` config file. Every piece of Google Cloud code is gone. This is a
major version because commands and settings were removed.

### Removed

- `sobres secrets set` and `sobres secrets list` (Secret Manager).
- `sobres deploy cloud-run check|plan|apply|destroy` and the Terraform module and
  bootstrap that shipped inside the package. The Docker commands
  `sobres deploy check|compose|env|health` stay.
- `sobres doctor --cloud` and every check it ran (gcloud login, project,
  Terraform, state bucket, IAM, Secret Manager).
- `sobres init --mode`: there is no longer a local-or-cloud choice.
- The settings `gcp_project`, `gcp_region`, `secrets_backend`, `cloud_env`,
  `auth_backend`, `auth_allowlist`, `firebase_web_key` and
  `session_signing_key`, with their `SOBRES_*` environment variables.
- The Firestore storage backend. A `firestore://` `db_url` now exits 3 and says
  to unset `db_url` to use the default SQLite database.
- Firebase managed sign-in for the web UI: the `/api/v1/auth/session` route, the
  session cookie, its CSRF check and the viewer and owner roles, plus the sign-in
  page in the frontend and its `firebase` dependency. The local web UI signs in
  with the deployment token exactly as before.
- The `cloud` extra (`google-cloud-firestore`, `google-auth`); `sobres[all]` and
  the container image no longer install it.
- The Terraform format and validate step in CI.

### Changed

- `sobres init` asks no local-or-cloud question and always sets up locally.
- A setting removed by a release no longer breaks the tool. If your config file
  still has one, every command ignores it, `sobres doctor` warns and names it
  with the fix, and `sobres config unset <key>` removes it. Environment
  variables for removed settings are ignored.
- `sobres uninstall` no longer looks for a local Terraform working directory.

### Upgrading from a cloud-mode 1.x install

1. Run `sobres doctor`. The `retired-settings` line lists each removed key in
   your config file.
2. Run `sobres config unset <key>` for each one it names.
3. If `db_url` points at `firestore://`, run `sobres config unset db_url` to use
   the local SQLite database. Data in Firestore is not copied.
4. sobres does not delete anything in your Google Cloud project. The Cloud Run
   services, Firestore database, buckets, Secret Manager secrets and service
   accounts that `sobres deploy cloud-run apply` created are still there and
   still billed. Remove them in the Google Cloud console.

## [1.4.0] - 2026-09-28

The first code of the pre-earnings options research
([0018](openspec/changes/0018-pre-earnings-options-poc/), slice A1, #109). It is
pure library code under `sobres.core.options`, with no new command yet. Research
tooling, not investment advice.

### Added

- `sobres.core.options.models`: frozen models for the options research. Every
  timestamp must be timezone-aware; a naive one is a usage error, because a
  replay that guesses a zone is a lookahead bug.
- `sobres.core.options.calendar`: exchange-session arithmetic for earnings
  windows. T-1 is the last NYSE session strictly before the release's New York
  date, so a Tuesday release before the open or after the close both give
  Monday. Holidays and early closes follow the NYSE schedule; a special closure
  is passed in explicitly.
- `sobres.core.options.eligibility`: contract and event eligibility (OD2, OD4)
  that returns the specific rejection reason instead of assuming a contract is
  usable.
- `sobres.core.options.universe`: the universe by market cap, sector and study
  window (EO13, OD13). A cap or sector taken from today's data carries a flag
  into the result.
- `scripts/dev-env.sh`: the commit gate now runs from each checkout's own
  `.venv`, so a second worktree no longer borrows another checkout's tools.

## [1.3.0] - 2026-09-28

Setup now gets you connected. `sobres init` asks for every key that unlocks
something (FRED, the Alpaca paper-trading pair, Massive), shows what each one
buys and the exact page that issues it, hides what you type, and verifies it.
`sobres uninstall` removes your keys and data along with the package, which
`pip uninstall` cannot do. OpenSpec [0020](openspec/changes/0020-keys-and-clean-uninstall/).

### Added

- `sobres init` asks for `alpaca_key_id`, `alpaca_secret_key`,
  `alpaca_environment` and the new `massive_api_key` by default, after
  `fred_api_key`. They were advanced settings, so trading never came up during
  setup. Each key prompt prints a `why:` line on what it unlocks and an
  `obtain:` line with the sign-up and key pages
  (https://fredaccount.stlouisfed.org/apikeys,
  https://app.alpaca.markets/paper/dashboard/overview,
  https://massive.com/dashboard/keys). Every prompt is still skippable with
  Enter. `trading_live_enabled` stays advanced.
- `massive_api_key` (`SOBRES_MASSIVE_API_KEY`): a secret setting verified with
  one request to `https://api.massive.com`, the key sent only in an
  `Authorization: Bearer` header. In cloud mode it maps to the optional Secret
  Manager secret `sobres-api-key-massive-key`, bound to no runtime until the 0018
  options adapter reads it. No command uses Massive data yet.
- The Alpaca pair is verified as a pair: `init` offers one `GET /v2/account`
  against the chosen environment once both keys are entered, and `sobres doctor`
  gains `setting-live:alpaca_credentials`.
- `sobres doctor` in a terminal offers to enter any API key that is not set,
  without echo, saves it at mode 0600 and re-runs the checks. `--keys` asks for
  every key again; `--no-prompt-keys`, `--format json|csv`, a pipe and the API
  never prompt. Fix hints for keys now point at `sobres doctor --keys` first, so
  the suggested command keeps the key out of shell history.
- `sobres uninstall`: lists every path, asks (or `--yes`), then removes the
  config file, the SQLite database with its `-wal`/`-shm`/`-journal` sidecars
  and migration backups, the log file and its rotations, and the default sobres
  directories once empty, and finally runs `pip uninstall -y sobres`,
  `pipx uninstall sobres` or `uv tool uninstall sobres`. `--dry-run`,
  `--keep-data` and `--files-only` narrow it. It never removes a directory
  holding files it did not name, never touches a PostgreSQL or Firestore
  database, and never touches Google Cloud. Terminal only.
- `DATA.md` lists every data provider, what it supplies, its key and its doctor
  line, and explains why `provider:*` lines report 400, 401 or 429 as reachable.

### Changed

- `sobres upgrade` says the config file and database were kept and points at
  `sobres doctor` for any key the new version asks for.
- `docs/INSTALLATION.md`, the README install section and the landing page cover
  the three keys, upgrading and uninstalling; the extras table adds `data` and
  `cloud`.

### Fixed

- `sobres upgrade` split its pip command on spaces, so an interpreter under a
  path with a space (a virtualenv in `My Drive`, `Program Files`) could not
  upgrade. Upgrade and uninstall now run argv lists.
- `sobres uninstall` on Windows failed with `WinError 32` when a log file was
  configured: the process still held the file it was deleting. The log-file
  handler is now closed first. This is also why 1.3.0's first release run
  stopped at the Windows test job and published nothing.

## [1.2.0] - 2026-09-28

sobres can now run in your own Google Cloud project as well as on your
machine. `sobres init` asks which, keys go to Secret Manager in cloud mode,
`sobres deploy cloud-run` drives the bundled Terraform module, Firestore is a
second storage backend, and the hosted web UI signs people in with Google or an
emailed link. Install the cloud pieces with `pip install "sobres[cloud]"` (also
in `sobres[all]`).

### Added

- Managed sign-in for the hosted profile (0018 D3, ADR 0001 accepted 26
  September 2026, #91). With `auth_backend = firebase` the web UI offers
  "Continue with Google" and an emailed sign-in link through Firebase
  Authentication; the server verifies the identity token (signature, issuer,
  audience, expiry, a recent sign-in, a verified address) behind an
  `IdentityVerifier` port, admits only the addresses in `auth_allowlist`
  (`address[:owner|viewer]`), and issues its own HMAC-signed, HttpOnly, Secure,
  SameSite=Strict session cookie bounded to eight hours whose CSRF token every
  state-changing request must echo. Viewers run and read; owners also change
  settings and cancel jobs. The deployment token is not honoured in any form in
  this mode. New settings `auth_backend`, `auth_allowlist`, `firebase_web_key`
  (the public browser key) and `session_signing_key` (a Secret Manager secret in
  cloud mode, bound to the web identity alone), each with a doctor line and its
  fix; `sobres doctor` gains an `auth` line and `doctor --cloud` a
  `cloud:sign-in` line. The Terraform module sets the hosted runtime to the
  firebase backend, passes the allowlist and browser key as variables (plan
  refuses a compute tier nobody could sign into), enables the Identity Toolkit
  API and opens transport-level access so the sign-in page loads while every
  API route past health and auth stays closed. The Firebase SDK is a lazy
  chunk the page fetches only from a server that names the backend.
- `sobres init` opens by asking where sobres runs: local (SQLite and keys in
  the 0600 config file) or cloud (keys in Secret Manager in your Google Cloud
  project, the hosted profile deployed with `sobres deploy cloud-run`). Cloud
  asks for the project id (validated) and region, neither defaulted, and sends
  each key typed to Secret Manager. `--mode local|cloud` answers it up front.
  The answer is all-or-nothing: cloud mode keeps no SQLite database on the
  machine (state commands refuse and point at `sobres init --mode local`, the
  storage doctor lines skip, and a local database still configured is a
  failing `mode` line), while local mode touches no cloud at all.
- Firestore storage adapter (0018 D1) behind the storage port, selected by
  `SOBRES_DB_URL=firestore://<project>/<database>` and installed by the new
  `cloud` extra (in `all` and in the image). It implements every repository
  (observations, key/value, portfolios, watchlists, goals, runs, jobs, trades)
  over Firestore documents with an atomic unit of work, and passes the shared
  storage conformance suite through its in-memory driver. The Terraform module
  now wires the service and jobs to the database it creates, enables
  point-in-time recovery, schedules daily managed backups kept 30 days, and
  declares the composite indexes the adapter's queries need.
- `sobres update`: the same command as `sobres upgrade`, pulling the newest
  release from PyPI with whatever installed sobres here.
- Google Cloud deployment from the CLI (0018 wave D4a, #89). Settings
  `gcp_project`, `gcp_region` (no defaults; a cloud command without a project
  exits 3 naming the fix), `secrets_backend` (`file` | `gcp`) and `cloud_env`.
  `sobres doctor --cloud` reports gcloud login, project, the pinned Terraform
  range, the state bucket, IAM and every Secret Manager secret by name with its
  fix. `sobres secrets set <setting>` prompts without echo and forwards the value
  from memory to `gcloud secrets versions add --data-file=-`; the argument form
  is refused, and in `gcp` mode so is `config set` of a secret. `sobres secrets
  list` shows names and versions only. A missing secret is asked for at the two
  moments it matters, with a note that it is stored securely in Secret Manager
  in the operator's project: `sobres init` in gcp mode forwards each key typed
  (and offers to move one found in the file), and `deploy cloud-run plan|apply`
  ask before touching Terraform; without a terminal both report the name and
  the fix. `sobres deploy cloud-run check|plan|apply|destroy` take the project as an explicit
  `--project <id>` on every call (never from a setting, validated, refused when it
  disagrees with a configured `gcp_project`) and drive the Terraform module that
  now ships inside the package: remote state in the project's own bucket, a saved plan applied exactly
  or refused (missing, stale, local state, HTTP), and a destroy that keeps the
  buckets and Firestore database unless `--include-data` is confirmed twice with
  a verified export on record. After an apply, `deploy cloud-run check` and `doctor --cloud` also
  diagnose the running deployment: the service and its image against the last
  apply, the health endpoint, runtime identities' access to each bound secret,
  jobs, schedules and Terraform drift, each with its fix. CI formats and
  validates the module with no credentials and never applies it. The hosted runtime itself (D1–D3) and
  `deploy cloud-run test` (D4b) are still planned.

### Changed

- Publication is armed. The `PAGES_ENABLED`, `RELEASE_ENABLED` and
  `DOCKER_RELEASE_ENABLED` repository variables are gone: the landing page
  deploys on every push to `main` that touches `site/`, and PyPI and the
  container image publish whenever `src/sobres/__about__.py` names a version the
  index does not have. Quality gates are unchanged — a red CI run, a failed
  Lighthouse audit, a missing CHANGELOG section or a failed Trivy scan still
  publishes nothing. To hold a release for a human, add required reviewers to
  the `pypi` environment (see [docs/RELEASING.md](docs/RELEASING.md)).

## [1.1.0] - 2026-09-16

First release published to PyPI. 1.0.0 was prepared but never uploaded, so this
is the first version available as `pip install sobres`. It carries the whole
foundation and portfolio optimization from 1.0.0 plus everything below:
persistence, the web UI and API, the Docker image, the landing page, factor
analysis, goal planning, VAR/BVAR forecasting and GARCH econometrics, exchange
rates and PPP,
and the onboarding and correctness fixes that followed the merge.

### Added
- **Exchange rates and purchasing power parity (change 0010).** `sobres fx
  rates|convert|attribution|hedge` (exact local/currency/cross decomposition,
  currency risk with correlations and exposure, covered-interest-parity
  hedging with its caveat, carry-forward stated) and `--hedged` on the
  optimizer; `sobres ppp compare|relative|reer|adjust-goal` (absolute and
  relative PPP kept apart, valuation gaps in words with mandatory framing,
  BIS real effective rates taken as published, goals restated at another
  price level beside the market-rate figure); `sobres plan … --save-goal`.
  New keyless providers: World Bank ICP (default), OECD, BIS, with vintages
  carried and stale benchmarks flagged (`SOBRES_PPP_PROVIDER`,
  `SOBRES_PPP_STALE_YEARS`).
- **Broker execution (change 0016).** `sobres trade preview|execute|positions|
  orders|status|history|close` invest a saved portfolio through a Sobres-owned
  broker port; Alpaca (Trading API v2 over httpx, paper and live hosts) is the
  first adapter and a deterministic fake broker shares its conformance suite.
  Whole-share sizing from weights, budget, holdings, pending orders and fresh
  quotes (stale quotes refused); a plan hash that `execute` must match; the
  intent persisted before the first order leaves; per-order broker state with
  `unresolved` for a submission that timed out, reconciled by `status`;
  average-cost realized/unrealized P&L with cash flows kept apart; records in
  migration v3 that `cache clear` never touches. Paper by default; live needs
  `SOBRES_ALPACA_ENVIRONMENT=live`, `SOBRES_TRADING_LIVE_ENABLED=true`, `--live`
  and a typed account confirmation; `execute`/`close` refuse over HTTP. New
  settings `SOBRES_ALPACA_KEY_ID`, `SOBRES_ALPACA_SECRET_KEY` (secrets) with an
  `alpaca` doctor check.
- **Econometrics and forecasting (change 0009, revised).** `sobres econ
  forecast` fits a joint ridge VAR (default) or a Minnesota-prior BVAR over the
  keyless `equity-basic` state — split-only log return, market return, log
  realized volatility, change in log dollar-volume activity, optional
  `--sector` — with lag and shrinkage selected on three chronological inner
  blocks (purged), a held-out evaluation over the last 252 sessions against
  no-change and training-mean controls (return/price RMSE and MAE, direction
  accuracy, out-of-sample R², 80%/95% coverage and width), and a price table
  with mandatory 80%/95% bounds from a joint residual block bootstrap with
  parameter refits (VAR) or posterior-predictive draws (BVAR); the point is the
  median price draw and the seed is printed. `econ evaluate` scores both models
  and the controls on identical held-out dates. `sobres econ diagnose` (ADF and
  KPSS with disagreement stated, ACF/PACF with bounds), `econ volatility`
  (GARCH, EGARCH, EWMA; annualized; simulated bands; seed printed) and `econ
  regress` (hac/hc0–hc3/none named, VIF over 10 flagged, R², F, Durbin-Watson,
  Breusch-Pagan) are unchanged. A GARCH constant-correlation covariance joins
  the optimizer's estimator registry. Bare symbols resolve through a FRED
  catalog, never by length or digits. The econ extra gains `arch`; without it
  every `econ` command exits 3 with the install hint.
- **Goal planning (change 0008).** `sobres plan retire|house|car|education|goal`:
  a funding solver for any one of target, time, contribution and return; FIRE
  math ported from fire-calculator with its golden fixture; real (default,
  Fisher-deflated, CPI from FRED or a stated 2.5% fallback) or nominal, every
  amount labelled; Monte Carlo by default and moving-block bootstrap on real
  return history, with the success probability, the 10th–90th percentiles and
  the seed printed; the deterministic figures labelled as the median case; the
  4% rule named as an assumption; taxes stated as not modeled.
- **Equity and factor analysis (change 0007).** `sobres analyze factors`
  (CAPM, FF3, FF5, FF5+momentum on excess returns; OLS and Newey-West
  statistics per term; annualized alpha with an explicit "not distinguishable
  from zero" statement; `--rolling` loadings; a multi-ticker comparison table
  in the order supplied) and `sobres analyze stock` (price summary, risk panel,
  CAPM beta, current fundamentals with the point-in-time caveat).
  `core/factors.py` is numpy-only; `statsmodels` stays an extra.

### Changed
- **Settings over HTTP are an explicit subset.** `db_url`,
  `otel_exporter_otlp_endpoint`, `otel_traces_exporter` and `config_file` are declared
  `browser_editable=False`; `PUT /api/v1/settings` refuses them with a usage error
  before writing anything. `sobres config set` is unchanged.
- **Landing page.** The "what ships today" list now includes factor analysis, goal
  planning, econometrics and FX/PPP (all in 1.1.0); the roadmap names what is actually
  unshipped. A hosting-inquiry link opens a public GitHub issue form that asks for no
  credentials or financial records. The Pages deploy job runs only when the repository
  variable `PAGES_ENABLED` is `true`; the build and Lighthouse audit run regardless.
- **OpenSpec ledgers reconciled.** Change 0013 (template alignment / package
  migration) is superseded; its R0/R1/R2 prerequisites and spec requirement were removed
  from 0002–0010, whose task ledgers now check against the tests that prove them on
  `main`. `openspec/project.md` describes the layout that exists.
- **The risk-free rate is always sourced, never an assumed zero (change 0015).**
  Without a FRED key, USD runs take the 1-month Treasury bill return Ken French
  publishes with the factor files -- keyless, dated, already a recorded
  provider. With a key, FRED DTB3 as before; a FRED failure falls through to
  Ken French rather than to zero. The selection is announced on stderr and in
  provenance. A non-USD run without `--risk-free` is a usage error naming the
  flag, and a source that does not cover the window is insufficient data.
- **`sobres init` asks one question (change 0014).** Settings now carry an
  `advanced` tier; the wizard prompts only for the FRED key and says how many
  advanced settings it did not ask. `sobres init --advanced` walks all of them,
  and `--set`, `sobres config set`, the environment and the settings page reach
  them as before.
- **`--start` has a default.** Every window-taking command runs without dates:
  `start` is five years before `end`, which defaults to today; the resolved
  window is in the result's provenance.
- **Usage errors show a worked example.** Every command with a required
  parameter declares one, and the hint leads with it:
  `try: sobres analyze stock NVDA --fill drop  (or: sobres analyze stock --help)`.

### Fixed
- **`risk_parity` no longer fails to converge on a low-volatility asset.** With
  roughly equal expected returns and one volatility far below the others -- a bond
  fund among equities -- SLSQP's QP subproblem reported its constraints as
  incompatible from the equal-weight start, so the objective raised instead of
  returning weights. It now retries from the inverse-volatility weights, which are
  the exact equal-risk-contribution solution for a diagonal covariance. Cases that
  already converged are unaffected: the original start is still tried first.
- **A base `pip install sobres` works again.** `cli/commands/serve.py` imported
  `sobres.api` at module scope, and `sobres.api` imports FastAPI from the `[web]`
  extra. Because command registration imports every module under `cli/commands/`,
  a base install failed on *every* command with `ModuleNotFoundError: fastapi` --
  `--version` and `--help` included. The import is now deferred into the two
  functions that use it. CI gained a base-install smoke job (no extras) that runs
  the keyless `init`/`doctor`/`data` path, and an architecture test forbids any
  command module from importing an optional dependency at module scope.
- **The source distribution no longer ships `legacy_code/`.** Hatchling's default
  sdist included every non-ignored path, so the pre-sobres R/Python prototype and
  its three `.rattle` datasets made up 15.5 MB of a 16.9 MB sdist. Excluding it
  takes the sdist to 1.45 MB, 91% smaller. The wheel was never affected, and the
  built SPA still ships in both.
- Cached factor frames came back with an empty `Mkt-RF` column: the
  observation cache upper-cased symbols before asking the provider. Keys are
  still stored upper-cased; the caller's casing is now restored on the way out.
- **Landing page (change 0006).** `site/`: a dark, static Vite + TypeScript page
  at ai-solutions-lab-llc.github.io/sobres with an efficient frontier that draws
  itself, a terminal replaying a recorded `sobres optimize markowitz` transcript,
  the in-sample-versus-walk-forward Sharpe gap, and two install commands. Every
  figure comes from `site/scripts/record_figures.py`; the version is generated
  at build time; bundle (150 KB), Lighthouse (95), content and third-party
  request rules are build gates; deployed to GitHub Pages from `main` with
  `pages: write` scoped to the deploy job. Design tokens now live in
  `frontend/src/theme/tokens.css`, shared by the app and the page.
- **Docker distribution (change 0005).** A multi-stage image with the CLI as
  its entrypoint (`aisolutionslab/sobres`, non-root uid 1000, `/data` volume,
  `HEALTHCHECK` on doctor's checks, no Node or build tooling at runtime), the
  `sobres deploy compose|env|check|health` group that generates and preflights
  the deployment from the resolved configuration, a loud failure when `/data`
  is not writable, container-aware `sobres open` and `sobres init`, and jobs
  that are never left "running" across a shutdown. CI exercises the documented
  quickstart against the built image; the release pipeline publishes the image
  for amd64 and arm64 from the exact wheel sent to PyPI, version-asserted,
  scanned, size-budgeted, with a BuildKit provenance attestation and an SBOM.
  Docs: `docs/DEPLOYING.md`.
- **Web UI and HTTP API (change 0004).** `sobres serve` (FastAPI over the same
  registry: `POST /api/v1/<group>/<name>` for every command, `/api/docs`,
  jobs with progress over SSE and cancellation, settings and doctor endpoints)
  and `sobres open` (starts the server if needed and opens a view). A React +
  TypeScript single-page app derived from the registry: generated forms with
  the equivalent command line, results with provenance and the disclaimer,
  an interactive efficient frontier, backtest charts, run history, saved
  portfolios and a settings page. Loopback by default; a hashed deployment
  token guards any other bind address. Install with `pip install "sobres[web]"`.
- **Local persistence (change 0003).** Schema version 2 with saved portfolios,
  watchlists, goals, run history and job records behind the storage port;
  `sobres portfolio`, `sobres watchlist`, `sobres run` and `sobres db` groups;
  `--portfolio <name>` wherever `--tickers` is accepted and `--save-run` on
  the analytical commands; `sobres db export` (SQLite backup API) and
  `sobres db repair` (recovery into a new file, original untouched);
  migrations tested against recorded prior-version fixtures.

### Removed
- **Univariate ARIMA forecasting.** The `econ forecast` ARIMA candidate (grid
  order selection, differencing, `--order`/`--auto`/`--criterion`/`--max-p`/`--max-q`)
  was replaced by the joint VAR/BVAR models above; `--model arima` exits 2 with the
  new example. Nothing had been published with it.
- **`legacy_code/`** and its three `.rattle` datasets (16 MB). The pre-sobres R
  optimizer and `yfinance` puller were fully ported; the allocation LP they
  solved is now documented in `docs/allocation-lp-reference.md`, including two
  places where the original code and its comments disagreed. The files remain in
  git history. The sdist exclusion added earlier is no longer needed and is gone.

## [1.0.0] - 2026-09-12

Prepared but never published; superseded by 1.1.0. The foundation plus portfolio optimization. From here the
CLI's command surface, its `--format json` shapes and the `sobres.core` public
functions are the compatibility surface.
### Fixed
- **PR #8 review corrections.** Prior-only decision rates, initial-capital drawdown,
  gap-preserving return intervals, CAPM benchmarks, target backtests, finite input
  validation, public covariance repair, exact frontier counts, typed risk output,
  cash-inclusive fees, solver protocol and analytic derivatives.
- Align release upload authentication with organization tokens and report disabled
  publishing accurately; production activation remains pending issue #21.
- **Foundation review corrections (change 0012).** Redact secret values in generic
  configuration commands; preserve factor identifiers and missing observations
  through the cache; back up committed SQLite WAL data before migration; and
  accept validated empty price windows such as weekends.
- Include the Yahoo price client in base installations. Allow optional setup
  answers to be empty, expose negative boolean flags, repair existing config
  permissions, and propagate failed onboarding health checks to the exit status.
- Reject currency conversion when any column lacks valid source currency metadata.

### Added
- **Portfolio optimization (change 0002).** `sobres optimize markowitz`
  (min variance, max Sharpe, target return, target risk, risk parity, equal
  weight; Ledoit-Wolf shrinkage by default; a concentration warning), `sobres
  optimize frontier`, `sobres optimize backtest` (walk-forward with weight
  drift, 10 bps default costs and an equal-weight benchmark on the same
  schedule) and `sobres optimize risk`. Returns, annualization, the risk panel
  (Sharpe, Sortino, Calmar, drawdown with dates, VaR/CVaR, skew, kurtosis,
  beta), expected-return and covariance estimators with PSD conditioning, and
  the budget-allocation LP ported from the legacy R script.
- `docs/why-your-backtest-looks-too-good.md`.
- **Foundation (change 0001).** The command registry and the Typer CLI
  generated from it; the settings registry behind `sobres init`, `sobres doctor`
  and `sobres config`; `sobres upgrade`; the storage port with its SQLite adapter,
  forward-only migrations and a shared conformance suite; the observation cache
  with per-dataset TTL and sub-range reuse; keyless yfinance, ECB and Ken French
  providers plus FRED behind a free key; the currency model (`CurrencyPair`,
  `convert`, sub-unit normalization, exact return conversion); structured
  logging to stderr with redaction and opt-in OpenTelemetry tracing; and the
  `sobres data`, `sobres cache`, `sobres config` and `sobres commands` groups.
- Test scaffolding: architecture and invariant suites, recorded-fixture
  provider tests, a scenario-coverage test, and `scripts/record_fixtures.py`.

### Changed
- **Renamed the project to `sobres`** (change 0011). The PyPI distribution,
  the import package, and the console script are all `sobres`; the `qf` and
  `quantfolio` names are gone with no compatibility shim, since nothing was
  ever published under them. The repository now lives at
  `AI-Solutions-Lab-LLC/sobres`.

## [0.0.1] - 2026-09-12

### Added
- Project scaffold: packaging (`hatchling`), the `qf` / `quantfolio` console
  scripts, and a Typer root application with `--version`.
- Spec-driven development plan for five milestones under `openspec/`.
- CI: lint, format, `mypy --strict`, and pytest across Python 3.11–3.13 on
  Linux plus 3.12 on macOS and Windows, wheel and sdist verification, and a
  dependency audit.
- Release pipeline: version-gated publishing to PyPI from `main` via Trusted
  Publishing, with PEP 740 attestations and an automatic GitHub release.

### Notes
- No analytical code yet. The spec deltas in `openspec/changes/` are the
  contract that later releases implement.
- Distributed as `quantfolio-cli` because the `quantfolio` name on PyPI is held
  by an unrelated package. The import package and CLI are both `quantfolio`.

[Unreleased]: https://github.com/AI-Solutions-Lab-LLC/sobres/compare/v2.5.0...HEAD
[2.5.0]: https://github.com/AI-Solutions-Lab-LLC/sobres/compare/v2.4.0...v2.5.0
[2.0.0]: https://github.com/AI-Solutions-Lab-LLC/sobres/compare/v1.4.0...v2.0.0
[1.4.0]: https://github.com/AI-Solutions-Lab-LLC/sobres/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/AI-Solutions-Lab-LLC/sobres/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/AI-Solutions-Lab-LLC/sobres/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/AI-Solutions-Lab-LLC/sobres/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/AI-Solutions-Lab-LLC/sobres/compare/v0.0.1...v1.0.0
[0.0.1]: https://github.com/espin086/Stocks/releases/tag/v0.0.1
