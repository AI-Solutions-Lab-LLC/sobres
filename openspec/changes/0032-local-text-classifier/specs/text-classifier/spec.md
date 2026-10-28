# text-classifier. delta (0032)

## ADDED Requirements

### Requirement: A text classifier behind an owned port

Short texts SHALL be labelled through a `TextClassifier` protocol in `data/text/base.py`
whose signature uses only sobres types (`Question`, `QuestionSet`, `Labels`). A question
SHALL be `choice`, `score` or `yes_no`, and a question set SHALL carry a version. The Laya
adapter SHALL be the only module that imports `laya` or `torch`, and every adapter SHALL pass
one shared conformance suite.

#### Scenario: TC1 Port contract on the fake adapter
- **WHEN** the fake adapter classifies three texts with `risk_taxonomy@1`, and again with an empty question set
- **THEN** the results SHALL come back in input order, each answering `risk_class` and `boilerplate`, with `choice` probabilities summing to 1 within 1e-6, and each SHALL carry the labeller id, revision and `risk_taxonomy@1`
- **AND** the empty question set SHALL return empty answers for each text

#### Scenario: TC2 No library type outside the adapter
- **WHEN** the architecture suite scans `src/sobres`
- **THEN** an import of `laya`, `torch` or `transformers` outside `data/text/adapters/` (and 0019's embedder adapter) SHALL fail the build
- **AND** no public signature outside the adapter SHALL name a Laya type

### Requirement: Optional install and actionable absence

The Laya adapter SHALL ship in the `nlp` extra, which SHALL NOT be part of `all`. With
`SOBRES_TEXT_CLASSIFIER=laya` and the extra missing, any consumer SHALL exit 3 with the
install command, and `sobres doctor` SHALL show a failing `extra:nlp` line carrying that fix.

#### Scenario: TC3 Missing extra
- **WHEN** `SOBRES_TEXT_CLASSIFIER=laya` is set in an environment without `laya` and `options scan-report --event-screen` runs
- **THEN** it SHALL exit 3 with `pip install "sobres[nlp]"` in the message and no traceback
- **AND** `sobres doctor --format json` SHALL report `extra:nlp` failing with the same fix, and the base wheel smoke test SHALL import `sobres` without torch

### Requirement: Reproducible labels

A run SHALL use one pinned model (repository, subfolder, revision) and SHALL record it, the
device and the question-set version with every label. Batches SHALL use a fixed size with no
length sorting, so the same text gets the same label whatever else is in the run. Probabilities
SHALL be compared with thresholds after rounding to 4 decimals.

#### Scenario: TC4 Same text, same label
- **WHEN** a text is classified alone, and again inside a run of 50 other texts in a different order
- **THEN** its answers SHALL be equal after rounding to 4 decimals, and both SHALL record the same revision and device
- **AND** a run with `SOBRES_TEXT_CLASSIFIER_OFFLINE=true` and no local checkpoint SHALL exit 3 naming `SOBRES_TEXT_CLASSIFIER_MODEL_DIR`, having made no network request

### Requirement: Thresholds decide what is kept

A label SHALL be kept only when its confidence is at or above the threshold fitted for that
label on the training half of a labelled set. Otherwise it SHALL be routed to the next labeller
or marked `unavailable`. It SHALL never default to a catch-all class. Threshold fitting and
routing SHALL be pure functions in `core/text/`.

#### Scenario: TC5 Keep, route, unavailable
- **WHEN** fitted thresholds are `legal-regulatory` 0.80 and `financial` 0.85, and three factors score `legal-regulatory` 0.91, `financial` 0.70 with an LLM configured, and `financial` 0.70 with no LLM
- **THEN** the first SHALL be kept as `legal-regulatory` by `laya@<rev>`, the second SHALL be sent to the LLM, and the third SHALL be `unavailable`, never `other`
- **AND** the run summary SHALL count one kept, one routed and one unavailable

#### Scenario: TC6 Thresholds from known answers
- **WHEN** thresholds are fitted for a target precision of 0.90 on a hand-built set where `legal-regulatory` scores 0.95, 0.90, 0.85 and 0.60 are correct, correct, wrong and correct
- **THEN** the fitted threshold SHALL be 0.90, the lowest score at which precision on the kept items is at least 0.90
- **AND** a kept classifier label's rationale SHALL be its two highest probabilities, never generated text

### Requirement: One label cache

Labels from any labeller SHALL be cached in one `LabelCache` repository keyed by input hash,
labeller id and revision, and question-set version. The repository SHALL be in the shared
storage conformance suite, and `sobres cache clear` SHALL NOT remove it.

#### Scenario: TC7 Cached labels are not recomputed
- **WHEN** 100 factors are labelled, then the same 100 plus 10 new ones are labelled with the same revision and question set
- **THEN** the classifier SHALL receive only the 10 new texts
- **AND** a change of revision SHALL relabel all 110, keeping the old rows

### Requirement: Doctor and settings

The settings `SOBRES_TEXT_CLASSIFIER`, `SOBRES_TEXT_CLASSIFIER_MODEL`,
`SOBRES_TEXT_CLASSIFIER_DEVICE`, `SOBRES_TEXT_CLASSIFIER_MODEL_DIR` and
`SOBRES_TEXT_CLASSIFIER_OFFLINE` SHALL be declared in `settings.py`, with `off` as the
classifier default. A `classifier:laya` doctor check SHALL verify that the pinned checkpoint is
present and loads.

#### Scenario: TC8 Classifier doctor line
- **WHEN** `SOBRES_TEXT_CLASSIFIER=laya` is set with the extra installed but the pinned revision not downloaded
- **THEN** `sobres doctor` SHALL show `classifier:laya` failing with the download command and the `SOBRES_TEXT_CLASSIFIER_MODEL_DIR` alternative
- **AND** the every-setting-has-a-check test SHALL pass with the five new settings

### Requirement: No prices, no direction

No text sent to a classifier SHALL contain a price, a return or a question about direction,
and no question set SHALL have an answer meaning buy, sell or hold.

#### Scenario: TC9 Question sets are direction-free
- **WHEN** the suite loads every bundled question set
- **THEN** none SHALL contain the words buy, sell, hold, bullish, bearish, price target or outperform in a key, instruction or option
- **AND** a text assembled for the event screen SHALL contain no quote or return from the scan report row
