# Tasks

One branch, one PR, `Closes #167`.

- [x] **1. `eod_quotes` takes one `get()` per contract, never follows `next_url`** →
      `tests/data/test_massive.py::test_ob1_quotes_take_one_request_per_contract_even_with_a_next_url`,
      `::test_ob1_a_contract_with_no_quote_is_one_request_and_no_observation`
- [x] **2. Port bounds on `contracts()`; Massive sends them; fixture and fake filter; conformance** →
      `tests/data/test_massive.py::test_ob2_contract_bounds_are_sent_on_every_request`,
      `::test_ob2_an_unbounded_call_sends_no_bounds`,
      `::test_ob2_contract_page_guard_names_the_bounds_asked_for`,
      `tests/data/options_conformance.py::test_contracts_respect_expiry_and_strike_bounds`
- [x] **3. `collect_event_inputs` passes an expiry window and strike band; inputs unchanged** →
      `tests/data/test_options_research.py::test_ob3_collect_bounds_every_contract_read_and_changes_no_input`
- [x] **4. `options iv` passes bounds** →
      `tests/cli/test_options.py::test_ob4_iv_reads_contracts_bounded_by_expiry_and_strike`
- [x] **5. Network proof: scan three large caps live; SPY probe bounded** →
      `tests/network/test_options_services.py::test_ob5_scan_one_large_cap_live_never_hits_a_page_guard`
      (marked `network`, excluded from CI)
- [x] **6. Release 2.2.1: `__version__`, `CHANGELOG.md`**
- [x] **V1. Verification**: `pytest -m "not network"`, `ruff check`, `ruff format --check`, `mypy`.
