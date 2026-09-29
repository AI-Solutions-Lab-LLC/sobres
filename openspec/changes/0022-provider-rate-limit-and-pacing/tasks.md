# Tasks

One local branch, one PR, `Closes #160`. Wave A is the helper and its tests;
wave B wires the adapters (each task is independent of the others in B once A
lands); wave C is the command-level behavior and verification. 0023 wave B
depends on A2 here (the Massive client must use the shared policy before its
pagination guard changes), so A lands first if both are worked in the same
session.

## Wave A: the helper

- [x] **A1. `data/ratelimit.py`: `RetryPolicy`, `Throttled`, `call_with_retry`, `RetryExhausted`** →
      `tests/data/test_ratelimit.py::test_delay_grows_1_2_4_8_16_capped_at_60`,
      `::test_full_jitter_stays_inside_bounds`,
      `::test_retry_after_seconds_and_http_date_win_over_computed_delay`,
      `::test_gives_up_after_n_attempts_and_reports_total_wait`,
      `::test_non_throttle_failures_are_not_retried`
- [x] **A2. `Pacer` and the `classify_http` / `classify_yfinance` classifiers** →
      `tests/data/test_ratelimit.py::test_fifty_paced_calls_never_exceed_the_rate`,
      `::test_first_call_never_waits`,
      `::test_http_classifier_names_429_and_5xx_only`,
      `::test_yfinance_classifier_accepts_the_exception_class_or_its_text`
- [x] **A3. Settings `provider_retry_attempts`, `yfinance_min_interval_ms`; doctor `retry-policy` line** →
      `tests/cli/test_settings.py` (declared, typed, advanced),
      `tests/cli/test_doctor.py::test_retry_policy_line_prints_the_schedule`,
      the existing every-setting-has-a-check invariant
- [x] **A4. Architecture rule: `time.sleep` only in `data/ratelimit.py` and adapters that inject `sleep`** →
      `tests/architecture/test_layering.py::test_no_real_sleep_outside_the_retry_helper`

## Wave B: adapters

- [x] **B1. yfinance `history` and `fundamentals` through the helper; per-run negative set; `provider.retry` logging** →
      `tests/data/test_yfinance.py::test_rate_limited_twice_then_succeeds_with_two_logged_waits`,
      `::test_a_symbol_refused_after_the_last_attempt_is_not_asked_again`,
      `::test_a_bad_symbol_still_fails_fast`
- [x] **B2. Massive client on the shared policy; `_retry_wait`, `MAX_RETRIES`, `MAX_RETRY_WAIT_S` removed; budget spent per attempt** →
      `tests/data/test_massive.py::test_429_429_200_succeeds_with_two_waits_and_three_budget_units`,
      `::test_five_429s_raise_provider_error_naming_attempts_and_wait`,
      every existing test in `tests/data/test_massive.py` and
      `tests/data/test_options_providers.py` unchanged
- [x] **B3. FRED, ECB, Ken French, World Bank/PPP wrapped (429 and 5xx); one-line reason in the PR for any left out** →
      `tests/data/test_fred.py::test_fred_retries_a_503_then_succeeds`,
      `tests/data/test_ppp_provider.py::test_world_bank_retries_a_429`,
      `tests/data/test_ken_french.py`, `tests/data/test_fx.py` (ECB) each gain one retry case
- [x] **B4. Pacer wired once per provider instance in `cli/context.py` and the provider factories** →
      `tests/cli/test_options.py::test_universe_shares_one_pacer_across_its_loop`

## Wave C: commands and proof

- [x] **C1. `FundamentalsUniverseSource.members()` reports refusal reasons; `options universe` renders `rate_limited`, counts it in coverage, exits 4 only when nothing resolved** →
      `tests/data/test_options_universe.py::test_refused_names_carry_the_rate_limited_reason`,
      `tests/cli/test_options.py::test_universe_degrades_per_name_when_yfinance_refuses`,
      `::test_universe_exits_4_when_every_name_is_refused`
- [x] **C2. Final-failure messages name the wait spent and the next step (`--refresh` later, fewer tickers, `lower options_request_budget`)** →
      `tests/test_errors.py::test_rate_limit_exhaustion_hint_names_the_wait_and_the_fix`
- [x] **C3. Network proof: `options universe --tickers JPM,BAC,C` and `options iv JPM` against live yfinance complete without a manual retry** →
      `tests/network/test_live_providers.py::test_universe_three_banks_completes_under_pacing` (marked `network`, excluded from CI)
- [x] **C4. `CHANGELOG.md` Unreleased entry, `DATA.md` retry column, `docs/` note on the two settings** →
      `tests/architecture/test_docs_links.py`
- [x] **V1. Verification**: `pytest -q` offline, `ruff check`, `ruff format --check`,
      `mypy --strict`, `openspec validate 0022-provider-rate-limit-and-pacing --strict`,
      no test sleeps for real (suite wall time unchanged within noise).
