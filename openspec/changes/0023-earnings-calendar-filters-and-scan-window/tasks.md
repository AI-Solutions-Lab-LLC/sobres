# Tasks

One local branch, one PR, `Closes #161`. Wave A is the port and adapter
(needs 0022 A1/A2/B2 merged or on the same branch first, because the Massive
client's retry moves onto the shared policy before its guard changes). Wave B
is the scan window. Wave C is output, docs and proof.

## Wave A: port and adapter

- [ ] **A1. `EarningsCalendarSource.events(..., tickers=None)`; fake, fixture and CSV sources accept and ignore or self-filter; conformance test** →
      `tests/data/options_conformance.py::test_events_filtered_by_tickers_keep_every_version`
- [ ] **A2. Recorded multi-page fixture for `/benzinga/v1/earnings` (three pages, two tickers, two versions each, one extra ticker)** →
      `tests/data/test_massive.py::test_pages_follows_every_next_url_and_returns_all_rows`
- [ ] **A3. Massive adapter sends `ticker.any_of` in chunks of 50, `limit=10000`, `sort=date.asc`; contracts keep 1000** →
      `tests/data/test_massive.py::test_ticker_filter_is_sent_on_the_request`,
      `::test_fifty_one_tickers_make_two_requests`,
      `::test_contract_pages_still_ask_for_1000`
- [ ] **A4. `pages(max_pages, describe)`; guard message names rows, pages, window, tickers and the three narrowing flags** →
      `tests/data/test_massive.py::test_page_guard_names_rows_pages_window_and_the_fix`

## Wave B: scan window

- [ ] **B1. `DEFAULT_SCAN_HORIZON_DAYS = 25` in `core/options/pipeline.py`; `SCAN_HORIZON_DAYS` removed from the CLI module** →
      `tests/core/test_options_pipeline.py::test_default_horizon_covers_the_entry_window_with_slack`
- [ ] **B2. Registry parameters `--horizon-days` (8..60), `--from`/`--to`, model validator for exclusivity and pairing; parity test passes** →
      `tests/cli/test_options_parameters.py::test_horizon_days_range_is_a_usage_error`,
      `::test_from_to_excludes_horizon_days`,
      `::test_from_requires_to`,
      `tests/api/test_parity.py`
- [ ] **B3. `_load` two-step for scan: forward fetch, universe, history fetch for admitted names only; backtest path unchanged** →
      `tests/cli/test_options.py::test_scan_fetches_forward_then_history_for_admitted_names_only`,
      `::test_backtest_still_makes_one_events_call`
- [ ] **B4. `universe --window-days` default 90 → 25; help text and EO21 default listing updated** →
      `tests/cli/test_options_parameters.py::test_universe_window_default_matches_scan_horizon`
- [ ] **B5. Wide `--from/--to` warns once that rows outside T-15..T-5 are filtered** →
      `tests/cli/test_options.py::test_wide_explicit_window_warns_once`

## Wave C: output, docs, proof

- [ ] **C1. Header lines and saved-run parameters carry both windows and the history name count** →
      `tests/cli/test_options.py::test_scan_header_and_run_record_carry_the_effective_windows`
- [ ] **C2. `CHANGELOG.md` Unreleased: horizon default 45 → 25, universe window 90 → 25, ticker filter at the API; 0018 `research.md` pointer to this change** →
      `tests/architecture/test_docs_links.py`
- [ ] **C3. Network proof: `scan --tickers <23 banks>` live; filtered vs unfiltered agree for three names on one day** →
      `tests/network/test_options_services.py::test_scan_twenty_three_banks_completes_live`,
      `::test_ticker_filter_returns_the_same_versions_as_unfiltered` (marked `network`, excluded from CI)
- [ ] **C4. No-`--tickers` scan in peak season completes or fails with the improved guard message, never the bare one** →
      `tests/cli/test_options.py::test_full_market_scan_never_shows_the_bare_page_error` (synthetic world with a 21-page transport)
- [ ] **V1. Verification**: `pytest -q` offline, `ruff check`, `ruff format --check`,
      `mypy --strict`, `openspec validate 0023-earnings-calendar-filters-and-scan-window --strict`,
      architecture suite green (no network in `core/`, vendor types in the adapter).
