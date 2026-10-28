# sec-filings. delta (0032)

## ADDED Requirements

### Requirement: The local classifier labels first, the LLM takes what it is unsure of

When `SOBRES_TEXT_CLASSIFIER` is not `off`, risk-factor taxonomy and boilerplate labels and
comment-letter topics SHALL come from the text classifier using `risk_taxonomy@1` and
`comment_letter@1`. Items under their fitted thresholds SHALL go to 0019's LLM step within its
budget, and otherwise SHALL be `unavailable`. Change summaries SHALL stay with the LLM. Every
label SHALL record who produced it (`labelled_by`). 0019's SF11 to SF13 SHALL still hold for
the items the LLM labels.

#### Scenario: SF17 Classifier first, LLM for the rest
- **WHEN** a backfill labels 1,000 risk factors with the classifier on, 850 scoring at or above their thresholds, a key configured and the budget covering 100 LLM calls
- **THEN** 850 SHALL be labelled by `laya@<rev>`, 100 by the LLM and 50 SHALL be `unavailable`
- **AND** the projected LLM cost before submission SHALL cover the 150 routed items only, and the manifest SHALL record the counts by labeller

#### Scenario: SF18 A mix states its sources and refuses a mixed comparison
- **WHEN** `filings risk NVDA --fy 2025` shows `rf_taxonomy_mix`, and the 2024 factors were labelled by a different revision
- **THEN** the row SHALL show the shares kept, routed and unavailable beside the mix
- **AND** `rf_taxonomy_shift` against 2024 SHALL be null with reason `labeller_changed`

### Requirement: The classifier becomes the default only after the study

`SOBRES_TEXT_CLASSIFIER` SHALL default to `off` until `docs/text-classifier-study.md` records,
on the held-out half of the labelled set, accuracy on kept labels no more than 5 points below
the LLM's and coverage of at least 70%. The study SHALL fit thresholds on the earlier half by
filing date only.

#### Scenario: SF19 Study split and the bar
- **WHEN** the study script runs on 400 labelled factors dated 2019 to 2025
- **THEN** thresholds SHALL be fitted on the 200 earliest by filing date, and accuracy, macro-F1, Cohen's kappa against the hand labels and against the LLM, calibration error and coverage SHALL be reported on the 200 latest
- **AND** the report SHALL state whether the bar is met, and no number from the latest 200 SHALL enter a threshold
