# Tasks

One branch, one PR (#193), closing #192. Work in wave order and check boxes as each task's
proving tests pass. Test files sit directly under `tests/core`, `tests/data`, `tests/cli`,
`tests/invariants` and `tests/architecture`.

## Wave A: prerequisites

- [x] **A1. Close-quote cache (#179)**: option quotes stored as observations (bid, ask, sizes,
      underlying, IV, delta, and a missing marker) and read back on the next run. →
      `tests/data/test_backtest_adapters.py::test_second_run_makes_no_quote_requests`,
      `::test_a_session_still_trading_is_not_cached`
- [x] **A2. All sectors by default** (design 12): `GICS_SECTOR_NAMES` default, `--sectors`
      filter, deprecated `--diversifier-sector` and `--all-sectors`, the `TECH` validator
      removed, help and generated client updated. →
      `tests/cli/test_options.py::test_bh1_default_universe_admits_every_sector`,
      `::test_bh2_deprecated_sector_flags_warn_and_change_nothing`,
      `tests/data/test_options_universe.py::test_bh1_default_config_admits_every_gics_sector`,
      `tests/cli/test_options_scan_report.py::test_sr28_every_sector_by_default`,
      `tests/architecture/test_no_tech_default.py::test_bh3_no_information_technology_default`
- [x] **A3. Migration 5 and the backtest repository** in the conformance suite; the v4 schema
      fixture recorded. → `tests/data/storage_conformance.py::BacktestConformance`
      (`test_bh4_backtest_repositories_round_trip`, `test_bh5_cache_clear_keeps_backtest_rows`),
      `tests/data/test_migrations.py`

## Wave B: pure core (`tests/core/test_backtest_lab.py`)

- [x] **B1. ParamSpec, ten-parameter limit, strategy-file parser.** →
      `test_bh6_eleven_parameters_are_refused`, `test_bh7_strategy_file_round_trips_with_its_hash`
- [x] **B2. PointInTimeView and the fill-after-cutoff rule.** →
      `test_bh8_read_after_cutoff_raises`, `test_bh9_perturbing_post_cutoff_data_changes_no_decision`
      (hypothesis), `test_bh10_fill_is_never_on_the_cutoff_session`
- [x] **B3. Cost model and deterministic runs.** → `test_bh11_known_answer_two_trade_ledger`,
      `test_bh12_same_inputs_same_seed_same_result`
- [x] **B4. `bracket-call` v1 with the as-is parameters and the BS target.** →
      `test_bh13_as_is_matches_the_0028_report_dates`, `test_bh14_bracket_event_return_is_debit_weighted`,
      `test_take_profit_and_stop_are_close_evaluated`, `test_dividend_and_history_exclusions`
- [x] **B5. `buy-and-hold`.** → `test_bh16_buy_and_hold_known_answer`
- [ ] **B5b. `iv-ramp-long-call` adapter over 0018's frozen strategy**, so both trades can be
      compared on one table. Not built in this change; `options backtest` still runs 0018.
- [x] **B6. Statistics.** → `test_bh17_quantiles_known_answer`, `test_bh18_wilson_interval_known_answer`
- [x] **B7. Power and design effect.** → `test_bh20_n_required_1212_and_3018`,
      `test_bh21_icc_estimator_known_answer`
- [x] **B8. Overfitting: reality check, DSR, PBO.** → `test_bh22_dsr_bailey_lopez_de_prado_example`,
      `test_bh23_pbo_is_high_for_pure_noise_trials`
- [x] **B9. Optimizer protocol, grid and random; split and embargo.** →
      `test_bh24_trial_zero_is_as_is`, `test_bh25_optimizer_never_sees_holdout_events`
- [x] **B10. Markdown report assembly and the verdict.** → `test_bh26_sections_in_order_with_n`,
      `test_bh27_verdict_names_each_failing_condition`

## Wave C: adapters, commands, skill

- [x] **C1. Optuna TPE adapter, `backtest` extra, doctor lists it.** →
      `tests/data/test_backtest_adapters.py::test_bh28_same_seed_same_trials`
- [x] **C2. Input loader** (reuses the 0028 fetch helpers and `_prior_ramp`; 8 to 16 parallel
      loaders; prefetched closes so quotes never call Yahoo). → `tests/cli/test_backtest.py`
- [x] **C3. `backtest strategy add|list|show|retire`.** →
      `tests/cli/test_backtest.py::test_bh31_run_refuses_an_unnamed_strategy`,
      `::test_bh32_changed_file_needs_new_version`
- [x] **C4. `backtest run`, `report`, `runs`, `trades`.** →
      `::test_bh33_fixture_run_persists_run_trials_trades`, `::test_bh34_report_regenerates_byte_identical`,
      `::test_bh12_same_inputs_same_report_body`, `::test_runs_and_trades_list_what_was_stored`
- [x] **C5. `backtest holdout` opened once.** → `::test_bh35_second_opening_refused_and_reopen_stamps`
- [x] **C6. `backtest sample-size`.** → `::test_bh36_sample_size_from_pilot`
- [x] **C7. Skill `.claude/skills/backtest/SKILL.md`, AGENTS.md pointer.** →
      `::test_bh37_every_named_command_and_flag_exists`
- [x] **C8. Registry parity** (route, form, manifest view, generated client, samples). →
      `tests/api/test_parity.py`, `tests/invariants/test_every_command.py`, `tests/test_redaction.py`

## Wave D: the first real tests (network, owner's machine)

- [x] **D1. Baseline run of the current strategy**: 2,281 resolved events (4,562 legs) over
      10 selection seasons; mean -11.4% (95% CI -15.2% to -7.6%).
      `runs/backtest/2026-09-30-bracket-call-v1-58a4c826.md`
- [x] **D2. Sample-size check**: sigma 53.4%, rho 0.032, design effect 8.19; 5,785 events
      needed for a 5% edge, 1,447 for 10%; minimum detectable edge at n = 2,281 is 8.0%.
- [x] **D3a. Optuna search** at ask and bid (142 trials): best +0.1% (CI -5.6% to +5.9%),
      reality-check p 0.97. `runs/backtest/2026-09-30-bracket-call-v1-a367b8a9.md`. An earlier
      search that let the fill vary is kept as `-94332e5d.md`; it is why costs are now fixed.
- [ ] **D3b. `backtest holdout` once**, on the trial the owner picks. Not opened yet.
- [ ] **D4. Same events under `iv-ramp-long-call`** (needs B5b).

## Wave E: release

- [x] **E1.** Version 2.6.0, CHANGELOG section, README quickstart, full offline suite, lint,
      format and mypy green, one PR.
