# Tasks

One branch, one PR, closing an implementation issue opened before work starts (#187 tracked
the spec and closes with it; #189 tracks the implementation) plus any sub-issues. Work in wave
order and check boxes as each task's proving tests pass.

Test files sit directly under `tests/core`, `tests/data`, `tests/cli` and `tests/invariants`
(the taxonomy test in `tests/architecture/test_layering.py` refuses subdirectories), so the
paths below differ from the first draft's `tests/core/options/`.

## Wave 1: pure core (no I/O)

- [x] **1. Reaction session and report membership** (`core/options/calendar.py`:
      `reaction_session`, `report_date`, `report_events`, `last_closed_session`) →
      `tests/core/test_options_scan_report.py::test_sr1_bo_eleven_and_ac_ten_sessions_share_a_report`,
      `::test_sr23_default_and_explicit_run_dates`,
      `::test_sr2_holidays_weekends_and_non_session_releases`
- [x] **2. `after_10bd` expiry and the strike bracket** (`strategy.select_expiry`,
      `scan_report.bracket`) →
      `::test_sr5_ten_sessions_qualifies_six_does_not`,
      `::test_sr6_bracketing_strikes_with_and_without_an_exact_match`
- [x] **3. Black-Scholes pricer, Brent inversion, Act/252 time** (`core/options/pricing.py`) →
      `tests/core/test_options_pricing.py::test_sr7_hull_known_answer`,
      `::test_sr9_iv_reproduces_the_mid_and_impossible_prices_are_named`,
      `::test_sr24_pricer_refuses_a_dividend_before_expiry`
- [x] **4. Dividend rule** (declared, projected, unavailable) →
      `tests/core/test_options_scan_report.py::test_sr15_declared_projected_and_after_expiry`,
      `::test_sr25_unavailable_dividend_data`
- [x] **5. Target IV from `ramp_history` with reaction-session offsets; row assembly; Exclude
      Reason vocabulary** →
      `::test_sr12_ramp_offsets_follow_the_reaction_session`,
      `::test_sr13_insufficient_history_blanks_every_option_field`,
      `::test_sr14_non_positive_target_iv_is_guarded`,
      `::test_sr16_reason_vocabulary_and_order`,
      `::test_sr8_worked_row_hand_computed` (expected values from the closed form, in the
      fixture with their derivation, never from the code under test)

## Wave 2: data

- [x] **6. `DividendSource` port, yfinance adapter, recorded fixtures, 1-day document cache, doctor
      line** → `tests/data/test_dividends.py`,
      `tests/cli/test_doctor.py::test_every_setting_and_provider_has_a_check`
- [x] **7. Rate block from 0015's proxy (continuous conversion, staleness warning, exit 5)** →
      `tests/core/test_options_pricing.py::test_continuous_rate_from_annual_yield`,
      `tests/cli/test_options_scan_report.py::test_sr11_rate_is_sourced_dated_and_never_zero`

## Wave 3: command and output

- [x] **8. Registry declaration `options.scan_report`, params on `SectorParams`, validators,
      per-name degrade** →
      `tests/cli/test_options_scan_report.py::test_sr3_unconfirmed_and_session_unknown_are_counted`,
      `::test_sr4_universe_parity_with_options_scan`,
      `::test_sr10_one_target_date_per_report`,
      `::test_sr17_one_provider_failure_does_not_end_the_report`,
      `::test_sr22_help_shows_defaults`, `::test_sr28_every_sector_on_request` (`--all-sectors`)
- [x] **9. Book1 file writer (atomic, `--overwrite`) and flat stdout CSV** →
      `::test_sr18_header_rows_match_book1` (with `tests/fixtures/scan_report/Book1.csv` as
      the owner supplied it), `::test_sr19_rerunning_a_day`, `::test_sr26_flat_csv_on_stdout`,
      `::test_sr20_empty_day_writes_headers_only`, `::test_sr21_reproducible_across_runs_and_log_levels`
- [x] **10. API route, UI form, OpenAPI document and generated client** →
      `tests/api/test_parity.py::test_every_command_has_a_route`, `tests/invariants/`,
      `::test_sr22_help_shows_defaults` (route, `frontend/openapi.json`, generated client,
      manifest form)

## Wave 4: skill and docs

- [x] **11. `.claude/skills/options-scan-report/SKILL.md` and the `AGENTS.md` link** →
      `tests/invariants/test_skills.py::test_sk1_skill_is_discoverable_and_well_formed`,
      `::test_sk2_every_command_and_flag_the_skill_names_exists`,
      `::test_sk3_preflight_steps`,
      `::test_sk6_verification_and_summary_steps`,
      `::test_sk4_exit_codes_are_mapped`,
      `::test_sk5_guardrails`
- [x] **12. Docs**: `docs/INSTALLATION.md` (the command, the file layout, local scheduling on
      macOS, Linux and Windows), the `CHANGELOG.md` section, a version bump (2.5.0)
- [x] **V1. Verification**: `python -m pytest -m "not network"`, `ruff check .`,
      `ruff format --check .`, `python -m mypy`. Then one live `options scan-report --out`
      run on this machine, recorded in `runs/` as
      `2026-10-08-options-scan-report-nasdaq100.md` (not CI).
