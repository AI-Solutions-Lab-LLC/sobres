# Tasks

One branch, one PR, closing the implementation issue opened before work starts. Work in wave
order and check boxes as each task's proving tests pass. Test files sit directly under
`tests/core`, `tests/data`, `tests/cli`, `tests/invariants` and `tests/architecture`.

## Wave A: prerequisites

- [ ] **A1. Massive quote cache (#179)**: historical option quotes stored as observations and
      re-read on the next run. → `tests/data/test_massive_quote_cache.py::test_second_run_makes_no_quote_requests`
- [ ] **A2. All sectors by default** (design 12): `GICS_SECTORS` default, `--sectors` filter,
      deprecated `--diversifier-sector` and `--all-sectors`, `TECH` validator removed, help,
      README, skill and generated client updated. →
      `tests/core/test_options_universe.py::test_bh1_default_universe_admits_every_sector`,
      `tests/cli/test_options.py::test_bh2_deprecated_sector_flags_warn_and_change_nothing`,
      `tests/architecture/test_no_tech_default.py::test_bh3_no_information_technology_default`
- [ ] **A3. Migration 0030 and four repositories** in the conformance suite (design 10). →
      `tests/data/test_storage_conformance.py::test_bh4_backtest_repositories_round_trip`,
      `::test_bh5_cache_clear_keeps_backtest_rows`

## Wave B: pure core

- [ ] **B1. Strategy protocol, ParamSpec, ten-parameter limit, strategy-file parser.** →
      `tests/core/test_backtest_strategy.py::test_bh6_eleven_parameters_are_refused`,
      `::test_bh7_strategy_file_round_trips_with_its_hash`
- [ ] **B2. PointInTimeView and the fill-after-cutoff rule.** →
      `tests/core/test_backtest_view.py::test_bh8_read_after_cutoff_raises`,
      `::test_bh9_perturbing_post_cutoff_data_changes_no_decision` (hypothesis),
      `::test_bh10_fill_is_never_on_the_cutoff_session`
- [ ] **B3. Engine and fill models; deterministic ledger hash.** →
      `tests/core/test_backtest_engine.py::test_bh11_known_answer_two_trade_ledger`,
      `::test_bh12_same_inputs_same_seed_same_hash`
- [ ] **B4. `bracket-call` v1 with the as-is parameters and BS target capture.** →
      `tests/core/test_backtest_bracket_call.py::test_bh13_as_is_matches_the_0028_report_dates`,
      `::test_bh14_bracket_event_return_is_debit_weighted`
- [ ] **B5. `iv-ramp-long-call` adapter and `buy-and-hold`.** →
      `tests/core/test_backtest_strategies.py::test_bh15_adapter_matches_options_backtest_ledger`,
      `::test_bh16_buy_and_hold_known_answer`
- [ ] **B6. Statistics** (design 5). →
      `tests/core/test_backtest_stats.py::test_bh17_quantiles_known_answer`,
      `::test_bh18_wilson_interval_known_answer`, `::test_bh19_bootstrap_p_value_is_seeded`
- [ ] **B7. Power and design effect** (design 6 worked example). →
      `tests/core/test_backtest_power.py::test_bh20_n_required_1212_and_3018`,
      `::test_bh21_icc_estimator_known_answer`
- [ ] **B8. Overfitting: reality check reuse, DSR, PBO.** →
      `tests/core/test_backtest_overfit.py::test_bh22_dsr_bailey_lopez_de_prado_example`,
      `::test_bh23_pbo_is_high_for_pure_noise_trials`
- [ ] **B9. Optimizer protocol, grid and random.** →
      `tests/core/test_backtest_optimize.py::test_bh24_trial_zero_is_as_is`,
      `::test_bh25_optimizer_never_sees_holdout_events`
- [ ] **B10. Markdown report assembly.** →
      `tests/core/test_backtest_report.py::test_bh26_sections_in_order_with_n`,
      `::test_bh27_verdict_names_each_failing_condition`

## Wave C: adapters, commands, skill

- [ ] **C1. Optuna TPE adapter, `backtest` extra, doctor check.** →
      `tests/data/test_optuna_adapter.py::test_bh28_same_seed_same_trials`,
      `tests/cli/test_doctor.py::test_bh29_missing_optuna_names_the_extra`
- [ ] **C2. Input loader for a window** (reuses 0018 `_load`, prints request estimate). →
      `tests/data/test_backtest_inputs.py::test_bh30_estimate_before_fetch_and_max_requests`
- [ ] **C3. `backtest strategy add|list|show|retire`.** →
      `tests/cli/test_backtest.py::test_bh31_run_refuses_an_unnamed_strategy`,
      `::test_bh32_changed_file_needs_new_version`
- [ ] **C4. `backtest run`, `report`, `runs`, `trades`.** →
      `tests/cli/test_backtest.py::test_bh33_fixture_run_persists_run_trials_trades`,
      `::test_bh34_report_regenerates_byte_identical`
- [ ] **C5. `backtest holdout` opened once.** →
      `tests/cli/test_backtest.py::test_bh35_second_opening_refused_and_reopen_stamps`
- [ ] **C6. `backtest sample-size`.** → `tests/cli/test_backtest.py::test_bh36_sample_size_from_pilot`
- [ ] **C7. Skill `.claude/skills/backtest/SKILL.md`, AGENTS.md pointer.** →
      `tests/invariants/test_backtest_skill.py::test_bh37_every_named_command_and_flag_exists`
- [ ] **C8. Registry parity** (route, form, generated client). →
      existing `tests/invariants/` parity suite passes with the new commands

## Wave D: the first real tests (network, owner's machine)

- [ ] **D1. Baseline run of the current strategy**: `strategies/bracket-call-v1.toml` with
      the as-is values; `backtest run bracket-call-v1 --index sp500 --start 2023-10-01`.
      Done when at least 500 resolved events are recorded and the report is committed to
      `runs/backtest/` with a vault-root copy.
- [ ] **D2. Sample-size check** on D1's pilot sigma and rho; if `n < n_required`, widen the
      window or `--index all` and re-run, noting the change in the report.
- [ ] **D3. Optuna search**, 200 trials, then `backtest holdout` once on the chosen trial.
- [ ] **D4. Same events under `iv-ramp-long-call`**, so the 0018 and 0028 trades are compared
      on one table.

## Wave E: release

- [ ] **E1.** Version bump (minor), CHANGELOG section, README `backtest` section, full offline
      suite, lint, format and mypy green, one PR.
