# Tasks

Wave A (removal) and wave B (retired settings) are independent; wave C
(frontend, packaging, docs) follows A.

- [x] **A1. Delete `sobres.cloud`, `secrets` and `deploy cloud-run`** →
      `tests/test_local_first.py::test_no_cloud_commands_are_registered`,
      `tests/cli/test_registry.py::test_registration_count_matches_explicit_list`
- [x] **A2. Delete the Firestore adapter; refuse `firestore://` with the way out** →
      `tests/test_local_first.py::test_a_firestore_url_is_refused_with_the_way_out`,
      `tests/data/test_storage_port.py::test_unknown_url_scheme_exits_3_listing_backends`
- [x] **A3. Remove Firebase sign-in from the API; token auth unchanged** →
      `tests/api/test_api.py`, `tests/cli/test_serve.py`
- [x] **A4. Remove `doctor --cloud`, the `mode` check and the cloud-mode branches** →
      `tests/cli/test_doctor.py`, `tests/cli/test_doctor_keys.py`, `tests/cli/test_deploy.py`
- [x] **A5. `init` without `--mode`** →
      `tests/test_local_first.py::test_init_asks_no_local_or_cloud_question`,
      `tests/cli/test_init.py`
- [x] **A6. Move `terminal_only()` to `cli/terminal.py`; drop the Terraform workdir from uninstall** →
      `tests/cli/test_uninstall.py`
- [x] **B1. `RETIRED_SETTINGS`; `resolve()` skips them** →
      `tests/test_local_first.py::test_retired_settings_in_the_config_file_do_not_break_commands`,
      `tests/test_local_first.py::test_retired_environment_variables_are_ignored`
- [x] **B2. Doctor `retired-settings` line** →
      `tests/test_local_first.py::test_doctor_names_retired_settings`
- [x] **B3. `config unset` accepts a retired key** →
      `tests/test_local_first.py::test_config_unset_removes_a_retired_setting`
- [x] **C1. Frontend: drop the sign-in page and `firebase`; regenerate OpenAPI and the client** →
      `tests/ui/test_frontend_source.py`, `npm run check:client`, `npm run build`,
      `python scripts/export_openapi.py --check`
- [x] **C2. Drop the `cloud` extra, its Docker install and the Terraform CI step** →
      `tests/test_local_first.py::test_no_cloud_extra_or_dependency_ships`,
      `tests/cli/test_deploy.py::test_dockerfile_makes_the_cli_the_entrypoint_with_no_container_code_path`, actionlint
- [x] **C3. 2.0.0: version, CHANGELOG with upgrade note, CLAUDE.md** →
      `python .github/scripts/check_release.py`
- [x] **C4. Remove the cloud-mode scenario from 0020's spec** →
      `tests/architecture/test_scenarios.py::test_every_scenario_has_a_test`
- [x] **V1. Verification**: offline suite, ruff, ruff format, mypy --strict,
      `openspec validate 0021-local-first --strict`.
