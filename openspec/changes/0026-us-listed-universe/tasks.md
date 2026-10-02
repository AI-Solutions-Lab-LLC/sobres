# Tasks

One branch, one PR, `Closes #170`.

- [x] **1. `Fundamentals.exchange` / `exchange_name` from `info`** →
      `tests/data/test_yfinance.py::test_ul3_fundamentals_carry_the_listing_venue`
- [x] **2. `UniverseMember.exchange` / `us_listed`; the yfinance source maps venue codes; the synthetic world says `NMS`** →
      `tests/data/test_options_research.py::test_fundamentals_source_flags_every_member_as_of_today`
      (extended), `::test_ul3_the_source_sets_us_listed_from_the_venue_code`
- [x] **3. `UniverseConfig.us_only`; `exclusion_reason` gates listing first; `band_counts` keeps it** →
      `tests/data/test_options_universe.py::test_ul1_only_us_listed_names_are_admitted`,
      `::test_ul2_an_unknown_venue_is_excluded_and_counted`,
      `::test_ul4_market_any_admits_every_venue`
- [x] **4. `--market us|any` on `SectorParams`; `_universe_config` carries it; `options universe` shows `exchange`** →
      `tests/cli/test_options.py::test_ul5_universe_names_the_venue_and_the_listing_reason`,
      `::test_ul4_market_any_restores_every_venue`,
      `tests/cli/test_options_parameters.py::test_help_states_defaults`
- [x] **5. Docs: `docs/INSTALLATION.md` workflow note, `CHANGELOG.md` Unreleased**
- [x] **6. Release 2.3.0: `__version__`, `CHANGELOG.md`**
- [x] **V1. Verification**: `pytest -m "not network"`, `ruff check`, `ruff format --check`, `mypy`;
      live `options universe --tickers AAPL JPM TCEHY NESN.SW` on this machine (not CI).
