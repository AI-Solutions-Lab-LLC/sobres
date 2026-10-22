# Design

The spec deltas are the contract. This file says how, and what was rejected. Open owner
questions are in [questions.md](questions.md). Until they are answered, the defaults named
there apply.

## 1. Layout

```
data/text/
  base.py              TextClassifier Protocol, Question, Labels, QuestionSet (versioned)
  adapters/laya.py     the only module that imports laya or torch
  adapters/fake.py     answers from a fixture table; used by every offline test
  questions/           versioned question sets as data: risk_taxonomy_v1, comment_letter_v1, events_v1
core/text/
  routing.py           pure: apply fitted thresholds, decide keep / route / unavailable
  calibration.py       pure: fit per-label thresholds, agreement statistics (accuracy, Cohen's kappa, ECE)
  events.py            pure: rules over 8-K item codes + classifier labels -> event flags
data/storage/base.py   LabelCache repository (replaces 0019's LlmCache)
```

`core/` gets frames and dataclasses only: label probabilities in, decisions out. The adapter
logs load time, device and batch timings at INFO. `core/` logs nothing.
`tests/architecture/test_layering.py` gains the rule that `laya`, `torch` and `transformers`
are imported only under `data/text/adapters/` (and 0019's embedder adapter).

## 2. The port

```python
class TextClassifier(Protocol):
    id: str                 # "laya"
    revision: str           # pinned checkpoint commit
    def classify(self, texts: Sequence[str], questions: QuestionSet) -> list[Labels]: ...

@dataclass(frozen=True)
class Question:
    key: str
    kind: Literal["choice", "score", "yes_no"]
    instructions: str
    options: Mapping[str, str] | Sequence[str] | None   # label -> description, or ordered levels

@dataclass(frozen=True)
class Labels:
    answers: Mapping[str, Answer]   # Answer: value, confidence, probabilities
    labeller: str
    revision: str
    question_set: str               # "risk_taxonomy@1"
```

`yes_no` maps to Laya's `noul`. The mapping is the adapter's business. `Labels` never holds a
Laya dict. The conformance suite runs against the fake and, under `@pytest.mark.network`,
against the real adapter. It checks that output order follows input order, that every
question key is answered, that probabilities sum to 1 within 1e-6 for `choice`, that an empty
question set returns empty answers, and that the same input gives the same output (TC4).

## 3. Running Laya

- **Load.** `laya.load(repo, subfolder=..., revision=...)` when the model is pinned, or a
  local directory from `SOBRES_TEXT_CLASSIFIER_MODEL_DIR`. With `SOBRES_TEXT_CLASSIFIER_OFFLINE`
  set, the adapter refuses any download and exits 3 naming the model dir setting. We call the
  single checkpoint directly rather than Laya's `Router`, because the router picks a
  checkpoint per text by guessing the language. That makes the model a function of the input
  and breaks "one revision per run". Filings are English. A multilingual run is a different
  pinned model, chosen by setting.
- **Default checkpoint.** `convaiinnovations/laya`, subfolder `typed-decisions`
  (ModernBERT-large, 421M parameters, 1,024-token context). It is the one the vendor fine-tuned
  for typed decisions. The revision is pinned to a commit hash in `settings.py`, and changing
  it is a settings change with a CHANGELOG line.
- **Batching.** `predict_batch(texts, questions, batch_size=32, sort_by_length=False)`. The
  batch size is fixed so a rerun builds the same batches. `sort_by_length` is off because it
  changes batch composition with the input set. An input set that grows by one text must not
  move the other texts' scores (TC4).
- **Download size.** On first use the adapter logs one WARNING with the checkpoint's size and
  cache location (Hugging Face's `HF_HUB_CACHE`). That is Hugging Face's cache, not a sobres
  store. sobres writes nothing beside its database.
- **Device.** `auto` picks CUDA, then MPS, then CPU, and the result records which one was
  used. Scores may differ across devices in the last digits. A label is compared with its
  threshold after rounding to 4 decimals, and the device is recorded.

## 4. Filings labels (0019 consumer)

Question set `risk_taxonomy@1`:

- `risk_class` (`choice`): the seven 0019 classes, with the one-sentence descriptions from
  0019 design §4 as option text.
- `boilerplate` (`yes_no`): "Is this generic language that could appear in any company's
  filing?"

Question set `comment_letter@1`: `topic` (`choice`) over 0019's fixed topic list.

Routing per item, in `core/text/routing.py`:

1. Classifier confidence ≥ the label's fitted threshold → keep, `labelled_by = laya@<rev>`.
2. Otherwise, with `SOBRES_FILINGS_LLM_*` configured and budget left → send to the 0019 LLM
   step, `labelled_by = <llm model>@<prompt version>`.
3. Otherwise → `unavailable`, counted in the run summary.

The rationale line that 0019 SF11 asks for is generation. It comes from the LLM when the LLM
labelled the item. For a classifier label, the rationale is the top-two probabilities ("legal-
regulatory 0.91, financial 0.05"), and the spec says so (TC6).

`rf_taxonomy_mix` is computed from kept labels only. The feature row carries the share of
items routed and unavailable, so a reader can see how much of a mix came from which labeller.
A taxonomy shift between two years is computed only when both years were labelled by the same
labeller and revision. Otherwise the feature is `null` with reason `labeller_changed`, the same
rule 0019 applies to embeddings.

## 5. Event screen (scan-report consumer)

**Input.** For each row with a `buy` decision, the 8-K filings (0019 `FilingsSource`)
accepted in the 10 sessions before the run date's close, split into item sections and
exhibits 99.x. Point-in-time uses 0019's `available_at`: a filing disseminated after the
close counts from the next session.

**Rules first.** Item codes answer some events by themselves (`core/text/events.py`):

| Flag | Rule | Classifier question (for the free text) |
|---|---|---|
| `deal_pending` | — (Item 1.01 is any material agreement, too broad) | yes/no: the company itself agreed to be acquired or merged |
| `earnings_date_changed` | — | yes/no: the filing moves, delays or cancels a scheduled earnings release or call |
| `guidance_withdrawn` | — | yes/no: the company withdraws or suspends its financial guidance |
| `halt_or_delisting` | Item 3.01 | yes/no: trading halt, delisting notice or exchange transfer |
| `restatement` | Item 4.02 | — (the item code is the definition) |
| `bankruptcy` | Item 1.03 | — |

Free-text questions run on Items 1.01, 2.01, 7.01 and 8.01 and on exhibit 99.1, one text per
section, each truncated at 4,000 tokens with the truncation recorded.

**Output.** JSON `events: {flags: [{flag, p, source: {form, accession, item, available_at}}],
screened: n_texts, unscreened_reason?}`. The table shows the flags and the probabilities. A
row whose filings could not be read shows `unscreened: <reason>` and logs one WARNING per run
with the count. Unscreened is never shown as clean.

**Advisory.** By default a flag adds nothing to Exclude Reason (0028's vocabulary stays
fixed) and does not change `buy`. Q2 in questions.md asks the owners whether `deal_pending`
and `earnings_date_changed` should become exclusions. If they say yes, that is a scenario
change first.

**Backtest.** `backtest run max-itm-call-v1 --event-screen` applies the same screen to each
replayed event using only filings with `available_at` before the replayed entry. The report
shows the trades the screen would have flagged and their outcomes beside the unscreened
result. That is how the owners learn whether the screen is worth turning into an exclusion,
and it counts as in-sample evidence, labelled so.

## 6. Benchmark and agreement study

Two numbers decide whether the classifier becomes a default. Both are written to
`docs/text-classifier-study.md` by `scripts/text_classifier_study.py`, a research script that
uses the port and is not a registry command.

- **Speed.** Wall time per item and per 1,000 items for `risk_taxonomy@1` on 1,000 recorded
  risk factors, on the owner's laptop CPU and, where available, one GPU. Batch size 32. Load
  time is reported separately.
- **Agreement.** 400 risk factors and 400 8-K sections, hand-labelled by the owners (Q1), split
  50/50 by filing date: thresholds are fitted on the earlier half and scored on the later half.
  The study reports accuracy, macro-F1, Cohen's kappa against the hand labels and against the
  LLM's labels, the expected calibration error before and after thresholds, and coverage (the
  share kept at threshold). No number from the later half feeds a threshold.

**Bar for default.** On the later half, kept labels reach accuracy ≥ the LLM's accuracy minus
5 points, with coverage ≥ 70%. Below the bar, `SOBRES_TEXT_CLASSIFIER` stays `off` for filings
and the study says why. The event screen ships either way because it is opt-in and advisory,
and its table footer shows the study's numbers.

## 7. Settings and doctor

| Setting | Default | Notes |
|---|---|---|
| `SOBRES_TEXT_CLASSIFIER` | `off` | `laya`, `fake`, `off` |
| `SOBRES_TEXT_CLASSIFIER_MODEL` | `convaiinnovations/laya:typed-decisions@<commit>` | repo, subfolder, revision |
| `SOBRES_TEXT_CLASSIFIER_DEVICE` | `auto` | `auto`, `cpu`, `cuda`, `mps` |
| `SOBRES_TEXT_CLASSIFIER_MODEL_DIR` | unset | a local checkpoint; wins over the repo |
| `SOBRES_TEXT_CLASSIFIER_OFFLINE` | `false` | refuse downloads |

None is secret. Doctor: `extra:nlp` (laya importable, fix: `pip install "sobres[nlp]"`), and
`classifier:laya` when selected (checkpoint present at the pinned revision, fix: the one-line
download or the model dir setting; a load-and-classify smoke on one fixed sentence with
`--live`). `sobres init` asks about the classifier only when the extra is installed.

## 8. Dependencies and CI

`nlp = ["laya>=<first tested version>,<next major>"]` (exact pins come from task 1). `all`
does not include `nlp`, so `dev` does not either. CI never installs torch. Every offline test
uses the fake adapter. The real adapter's conformance run is `@pytest.mark.network` in
`live.yml`. mypy: an override marks `laya` as untyped, only in the adapter module. `pip-audit`
runs on the base and `all` sets as today. A `pip-audit` of `nlp` runs in `live.yml`.

## 9. Rejected

- **Laya's `Router`** as the entry point: it picks the checkpoint per input by language guess
  (§3).
- **Laya's HTTP or MCP server**: a second process to manage for a call we can make in
  process. It is also a hosted-inference shape that 0021 rules out of the plan.
- **Zero-shot NLI pipelines** (`facebook/bart-large-mnli` and similar): one forward pass per
  label rather than one per text. That is seven passes for the taxonomy, and they are not
  trained for typed decisions.
- **Training our own classifier now**: we have no labelled set yet. The study creates one. A
  fine-tune is a later change, gated by the study.
- **Replacing the LLM outright**: change summaries are generation, and routing keeps the LLM
  where the classifier is unsure.
- **Making the event screen an exclusion by default**: no evidence yet. The backtest view
  (§5) produces it.
