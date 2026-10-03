# Tasks

One branch, one PR: `Closes #171`, `Closes #173`. Massive fundamentals are #174, not here.

- [x] **1. Timeouts classified as throttles; 429 needs a status** →
      `tests/data/test_ratelimit.py::test_rt1_a_timeout_is_retried_on_the_backoff_schedule_then_exhausted`,
      `::test_rt1_every_timeout_shape_is_named_and_other_failures_are_not`,
      `::test_rt2_the_yfinance_classifier_needs_a_status_not_a_bare_429`
- [x] **2. Massive timeouts retried, message says `timeout`** →
      `tests/data/test_options_providers.py::TestMassive::test_rt3_a_read_timeout_is_retried_and_spends_the_budget`
- [x] **3. 30 s yfinance history timeout; the exhausted-retry message and hint** →
      `tests/data/test_yfinance.py::test_rt4_the_live_history_read_is_bounded`,
      `::test_rt5_exhausted_yahoo_retries_say_what_to_do`
- [x] **4. Per-name degrade in the collector and the universe source** →
      `tests/data/test_options_research.py::test_rt6_collect_skips_a_name_whose_reads_fail_and_keeps_the_rest`,
      `::test_rt7_collect_raises_when_every_name_fails`,
      `::test_rt8_the_universe_source_degrades_on_any_provider_error`,
      `tests/cli/test_options.py::test_rt6_scan_with_one_timed_out_name_finishes_and_reports_it`,
      `::test_rt7_universe_with_every_lookup_failed_exits_4`,
      `::test_rt8_universe_degrades_on_a_timeout_and_on_a_failed_lookup`
- [x] **5. Constituents file, refresh script, `sobres.data.indexes`** →
      `tests/data/test_indexes.py`
- [x] **6. `--index` on `SectorParams`; applied in `_load` and `options universe`** →
      `tests/cli/test_options.py::test_ix1_the_default_index_is_applied_before_any_yahoo_lookup`,
      `::test_ix2_index_all_keeps_every_calendar_name`,
      `::test_ix4_explicit_tickers_are_not_filtered_by_the_index`,
      `::test_ix5_index_is_on_every_universe_command_and_defaults_to_nasdaq100`
- [x] **7. Fundamentals cache (7 days) over `series_meta`** →
      `tests/data/test_yfinance.py::test_fc1_fundamentals_are_cached_for_seven_days`
- [x] **8. OpenAPI document and client regenerated for `--index`**
- [x] **9. Docs (`docs/INSTALLATION.md`: `--index`, refreshing constituents, throttling), `CHANGELOG.md`, release 2.4.0**
- [x] **V1. Verification**: `pytest -m "not network"` with coverage, `ruff check`, `ruff format --check`,
      `mypy`; a live `options universe` smoke run on this machine (not CI).
