# Tasks

Wave A (settings) before wave B (wizard and doctor); wave C (uninstall) is
independent of both; wave D (docs) last.

- [ ] **A1. Keys are essential; `pitch` field; direct obtain URLs** →
      `tests/test_settings_tier.py::test_essential_settings_are_the_user_supplied_keys`
- [ ] **A2. `massive_api_key` with validator, doctor line and Secret Manager name** →
      `tests/data/test_massive.py`, `tests/cli/test_secrets.py::test_massive_key_maps_to_an_optional_unbound_secret`
- [ ] **A3. Alpaca pair doctor check** →
      `tests/cli/test_doctor_keys.py::test_doctor_verifies_the_alpaca_pair`
- [ ] **B1. Wizard prints pitch and URL; asks the essential keys; hides input** →
      `tests/cli/test_init.py::test_guided_wizard_asks_only_essential_settings`,
      `tests/cli/test_init.py::test_each_key_prompt_sells_the_key_and_links_where_to_get_it`
- [ ] **B2. Wizard verifies the Alpaca pair** →
      `tests/cli/test_init.py::test_wizard_verifies_the_alpaca_pair`
- [ ] **B3. Doctor offers missing keys; never for machine output** →
      `tests/cli/test_doctor_keys.py`
- [ ] **C1. `sobres uninstall`** → `tests/cli/test_uninstall.py`
- [ ] **C2. Upgrade message** → `tests/cli/test_upgrade.py`
- [ ] **D1. INSTALLATION.md, README quickstart, DATA.md, CHANGELOG** → docs review
- [ ] **D2. OpenAPI document regenerated** → `python scripts/export_openapi.py --check`
- [ ] **V1. Verification**: offline suite, ruff, ruff format, mypy --strict, a
      real `pip install` of the built wheel with `sobres uninstall` run against it.
