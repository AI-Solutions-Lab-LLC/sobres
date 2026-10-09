# Tasks

One branch, one PR, closing the 0029 issue (open it before implementation starts) plus any
sub-issues. Work in wave order and check boxes as each task's proving tests pass.

## Wave 1: templates and writer

- [ ] **1. Bundle the templates.** `scripts/build_excel_templates.py` (originals → `0.00%` IV
      cells), `src/sobres/templates/excel/*.xlsx`, and hatch includes for the wheel and the sdist →
      `tests/cli/test_excel.py::test_xl1_bundled_templates_differ_only_in_iv_format`,
      `tests/test_packaging.py::test_templates_ship_in_the_wheel`
- [ ] **2. `cli/excel.py` writer**: typed values, style copy past the formatted rows, fixed
      properties and zip timestamps, atomic write →
      `::test_xl2_written_workbook_looks_like_the_template`,
      `::test_xl3_long_report_stays_formatted`, `::test_xl4_typed_values`,
      `::test_xl5_iv_shows_as_percent`, `::test_xl6_same_inputs_same_bytes`
- [ ] **3. openpyxl dependency, doctor check, import rule** →
      `tests/cli/test_doctor.py::test_xl7_excel_templates_line`,
      `tests/architecture/test_layering.py::test_xl8_openpyxl_only_in_cli_excel`

## Wave 2: Options Scanner

- [ ] **4. `options scan-report --out` writes the workbook; remove the CSV file writer** →
      `tests/cli/test_options_scan_report.py::test_xl9_options_scanner_workbook`,
      `::test_sr26_flat_csv_on_stdout`, `::test_sr20_empty_day_writes_headers_only`,
      `::test_sr21_reproducible_across_runs_and_log_levels`, `::test_sr19_rerunning_a_day`

## Wave 3: Position Tracker

- [ ] **5. Migration and record fields** (`iv_at_purchase`, `target_iv`, `iv_note`) in the
      shared conformance suite → `tests/data/test_storage_conformance.py` (new fields round-trip,
      NULL for older rows)
- [ ] **6. `position record` computes and saves the IVs** →
      `tests/cli/test_options.py::test_pt3_ivs_saved_at_record_and_listed`
- [ ] **7. `options position tracker`**: rows, columns, computed fallback, reasons, empty →
      `tests/cli/test_options_position_tracker.py::test_pt1_open_closed_and_future_positions`,
      `::test_pt2_worked_row_hand_computed` (expected values from the closed form, with their
      derivation in the fixture), `::test_pt4_pre_0029_position_is_computed_not_rewritten`,
      `::test_pt5_no_quote_today`, `::test_pt6_nothing_open`, `::test_pt7_parity_and_help`
- [ ] **8. API routes, UI forms, OpenAPI document and generated client** → `tests/invariants/`
      parity suite

## Wave 4: skill and docs

- [ ] **9. Skill**: `.xlsx` verification and the tracker step →
      `tests/invariants/test_skills.py::test_sk6_verification_and_summary_steps`,
      `::test_sk8_tracker_step_and_limits`
- [ ] **10. Docs**: `docs/INSTALLATION.md` (the two workbooks, where they are written, attaching
      them by hand), `CHANGELOG.md` (the CSV file is replaced), version bump
- [ ] **V1. Verification**: `python -m pytest -m "not network"`, `ruff check .`,
      `ruff format --check .`, `python -m mypy`, `openspec validate 0029-excel-template-exports --strict`.
      Then open both workbooks from a live run in Excel and compare them with the templates by eye.
