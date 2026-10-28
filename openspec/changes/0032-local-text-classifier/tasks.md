# Tasks

One branch, one implementation PR, closing #209 plus any sub-issues. Work in wave order and
check each box when its proving tests pass. Waves 1 to 3 need nothing from 0019. Waves 4 and 5
need 0019's Wave A (EDGAR provider, item parser, `available_at`).

## Human-gated

- [ ] **H1. Labelled set (Q1).** The owners hand-label 400 risk factors and 400 8-K sections
      with the `risk_taxonomy@1` and `events@1` answers, using the labelling sheet that task 9
      generates. Blocks 10.
- [ ] **H2. Exclusion decision (Q2).** After the EV4 backtest view, the owners decide whether
      any flag becomes an Exclude Reason. A yes is a new scenario before any code.

## Wave 1: benchmark and pin (no sobres code)

- [ ] **1. Measure Laya on our text.** Install `laya` in a scratch venv, run `typed-decisions`
      on 1,000 recorded risk factors on the owner's CPU (and a GPU if one is available), record
      load time, ms per item at batch 32, and peak memory in `docs/text-classifier-study.md`
      §Speed. Pin the checkpoint commit and the `laya` version range → the study file and the
      `settings.py` default in task 3

## Wave 2: port, adapters, settings

- [ ] **2. Port, models, fake adapter, conformance suite** →
      `tests/data/test_text_classifier_conformance.py::test_tc1_port_contract_on_the_fake_adapter`,
      `tests/architecture/test_layering.py::test_tc2_no_library_type_outside_the_adapter`
- [ ] **3. Settings, `nlp` extra, doctor checks** →
      `tests/cli/test_doctor.py::test_tc3_missing_extra`, `::test_tc8_classifier_doctor_line`,
      `tests/cli/test_doctor.py::test_every_setting_and_provider_has_a_check`,
      the base-wheel smoke job unchanged
- [ ] **4. Laya adapter**: pinned load, fixed batches, offline refusal, device record →
      `tests/data/test_text_classifier_conformance.py::test_tc4_same_text_same_label` (fake and,
      `@pytest.mark.network`, real)

## Wave 3: pure core

- [ ] **5. Threshold fitting and routing** in `core/text/calibration.py` and
      `core/text/routing.py` → `tests/core/test_text_routing.py::test_tc5_keep_route_unavailable`,
      `tests/core/test_text_calibration.py::test_tc6_thresholds_from_known_answers`
- [ ] **6. Direction-free question sets** (`risk_taxonomy@1`, `comment_letter@1`, `events@1`) →
      `tests/architecture/test_question_sets.py::test_tc9_question_sets_are_direction_free`

## Wave 4: storage and filings (after 0019 Wave A)

- [ ] **7. `LabelCache` repository**, migration, in the conformance suite; 0019's `llm_cache`
      becomes this table → `tests/data/test_storage_conformance.py`,
      `tests/data/test_label_cache.py::test_tc7_cached_labels_are_not_recomputed`
- [ ] **8. Classifier-first labelling in 0019's pipeline** →
      `tests/core/test_filings_labels.py::test_sf17_classifier_first_llm_for_the_rest`,
      `tests/cli/test_filings.py::test_sf18_a_mix_states_its_sources`
- [ ] **9. Labelling sheet and study script** (`scripts/text_classifier_study.py`) →
      `tests/core/test_text_calibration.py::test_sf19_study_split_and_the_bar` on a fixture set
- [ ] **10. Run the study** on H1's set, write `docs/text-classifier-study.md`, and flip the
      filings default only if the bar is met → the study file

## Wave 5: event screen

- [ ] **11. Event rules and section texts** in `core/text/events.py` →
      `tests/core/test_text_events.py::test_ev2_item_codes_need_no_classifier`
- [ ] **12. `--event-screen` on `options scan-report`** (registry parameter; the API and form
      follow) → `tests/cli/test_options_scan_report.py::test_ev1_pending_acquisition_flagged`,
      `::test_ev3_advisory_and_honest_about_gaps`, and the `tests/invariants/` parity suite
- [ ] **13. `--event-screen` in the `max-itm-call-v1` replay** →
      `tests/core/test_backtest_events.py::test_ev4_no_look_ahead_in_the_replayed_screen`

## Close-out

- [ ] **14.** Full offline suite, ruff, format, mypy, strict OpenSpec validation; CHANGELOG
      entry; `status: implemented` in the proposal
