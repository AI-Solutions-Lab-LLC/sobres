# Tasks

One branch, one implementation PR, closing #199 plus any sub-issues. Work in wave order and
check each box when its proving tests pass. A1 to A8 are confirmed in
[questions.md](questions.md) with the owner; a changed answer changes the named scenario first.

## Wave 1: universe

- [x] **1. `nyse-nasdaq` snapshot.** Refresh-script step, filters, bundled list with `as_of` and
      source, `INDEXES` value → `tests/data/test_indexes.py::test_mx1_nyse_nasdaq_membership`
      (recorded `nasdaqlisted.txt` / `otherlisted.txt` under `tests/fixtures/`)
- [x] **2. Defaults: `nyse-nasdaq`, no cap band** for the four commands, and the doctor age line →
      `tests/cli/test_options_scan_report.py::test_mx2_no_cap_band_by_default`,
      `tests/cli/test_doctor.py::test_mx1_snapshot_age_line`

## Wave 2: core rules (pure, known answers)

- [x] **3. Max ITM selection and the cents gate** in `core/options/max_itm.py` →
      `tests/core/test_max_itm.py::test_mx3_always_the_highest_itm_strike`,
      `::test_mx4_gate_in_cents`
- [x] **4. The timeline (D13: 0028's report day is the entry, at its close)**; 0028's membership
      and ramp window unchanged → `tests/core/test_options_calendar.py::test_mx5_bo_and_ac_dates`,
      `tests/cli/test_options_scan_report.py::test_mxr1_the_report_is_the_days_buy_list`
- [x] **5. Levels and decisions** (target, `M`, take-profit, stop, time exit, `M ≤ 0`) →
      `tests/core/test_max_itm.py::test_mx6_take_profit`, `::test_mx7_stop_and_overshoot`,
      `::test_mx8_no_projected_profit`, `::test_mx9_time_exit_on_s_minus_1`

## Wave 3: scan report

- [x] **6. `buy` group and `Spread Wide: <group>` on the report**, workbook columns unchanged →
      `tests/cli/test_options_scan_report.py::test_mxr2_bought_group_and_wide_spread`,
      `::test_mx4_scan_date_gate`, `::test_mxr3_a_candidate_is_bought_at_the_closing_mid`,
      `::test_mx8_no_projected_profit_at_the_close`, and the 0029 workbook tests still green

## Wave 4: data port and storage

- [x] **7. `quote_at` and the `intraday` capability**, Massive and fixture adapters, conformance →
      `tests/data/test_options_conformance.py::test_mx17_nbbo_then_last_then_nothing`,
      `tests/cli/test_doctor.py::test_mx17_intraday_entitlement_line`
- [x] **8. Migration: `target_price` and `strategy` on positions**, in the shared conformance
      suite → `tests/data/test_storage_conformance.py` (round-trip, NULL for older rows)

## Wave 5: live checks

- [x] **9. `options check`** registry command, entries and exits, stale label →
      `tests/cli/test_options_check.py::test_mx10_two_check_times_only`,
      `::test_mx11_stale_quotes_are_labelled`, `::test_mx16_saved_levels_drive_the_decision`,
      and the `tests/invariants/` parity suite
- [x] **10. `position record` saves the target** →
      `tests/cli/test_options_position_tracker.py::test_mx16_record_saves_target_and_strategy`
      (beside 0029's record tests, which own the synthetic PTWO world it needs)

## Wave 6: backtest

- [x] **11. `options liquid-universe`** with budget and checkpoint →
      `tests/cli/test_options_liquid_universe.py::test_mx12_liquidity_scan`
- [x] **12. `max-itm-call` v1 replay and `strategies/max-itm-call-v1.toml`** →
      `tests/core/test_backtest_max_itm_call.py::test_mx14_mid_last_daily`,
      `::test_mx15_known_answer_trade`
- [x] **13. `--universe-file` and the survivorship headline** →
      `tests/cli/test_backtest.py::test_mx13_universe_file_required_and_stated`
- [x] **13a. At-least-$1,000 sizing** in the replay and its report rows →
      `tests/core/test_backtest_max_itm_call.py::test_mx18_fewest_contracts_reaching_1000`,
      `::test_mx19_totals_over_unequal_premiums`

## Wave 7: skill and docs

- [x] **14. Skill:** the 12:00 and 15:00 checks, local scheduler entries, `liquid-universe`
      before a backtest; every command and flag it names exists →
      `tests/invariants/test_skills.py`
- [x] **15. Docs:** `docs/` (the new rules, the bias statement), `CHANGELOG.md`, version bump
- [ ] **V1. Verification:** `python -m pytest -m "not network"`, `ruff check .`,
      `ruff format --check .`, `python -m mypy`,
      `openspec validate 0031-max-itm-call-strategy --strict`. Then one live `options check
      --at 12:00` and a 100-name `liquid-universe` run, compared with the quotes by eye.
