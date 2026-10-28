---
change: 0032-local-text-classifier
milestone: asymmetric information
depends_on: [0019-sec-filings-intelligence, 0028-daily-earnings-report, 0031-max-itm-call-strategy]
status: proposed
---

# 0032. A local text classifier (Laya): keyless labels for filings, and an 8-K event screen on the daily buy list

Issue: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/209.
Related: #79 (0019-D, LLM labelling), which this change narrows.
Open owner questions: [questions.md](questions.md).

This is a planning change. None of the settings, ports or report fields below exist until
its implementation PR lands.

## Outcome

Sobres labels short texts on the user's machine, without an API key, in milliseconds
per item, through an owned `TextClassifier` port. The first adapter is
[Laya](https://github.com/NandhaKishorM/laya) (Apache-2.0). Laya is an encoder (ModernBERT-large
or mmBERT-base) that answers typed questions about a text (`choice`, `score`, or yes/no
`noul`) with probabilities, all in one forward pass. It never generates text, so it has no
output to parse and nothing to hallucinate. Two consumers use it:

1. **0019 filings labels.** Each 10-K risk factor gets its taxonomy class and boilerplate
   flag, and each comment letter its topic, from the local classifier. The LLM (0019 §6) is
   kept for the items the classifier is not confident about, and for the one-line change
   summaries, which are generation and cannot be done by a classifier.
2. **An event screen on the daily buy list.** `options scan-report --event-screen` reads the
   8-K filings each buy-list name made in the last 10 sessions (0019's EDGAR provider). It
   flags events that break the pre-earnings trade: a pending acquisition of the company, a
   moved or withdrawn earnings date, withdrawn guidance, a trading halt or delisting notice,
   or a restatement. The flag is advisory by default. It goes in the JSON and the table, and
   never changes the workbook's columns.

```
$ sobres options scan-report --event-screen --format table
...
ticker  buy        event_flags                         event_source
ACME    candidate  deal_pending (0.94)                 8-K 2026-10-20 Item 8.01, acc. 0001234567-26-000123
BETA    candidate  -                                   3 filings read
GAMA    candidate  unscreened: no_text                 8-K 2026-10-19 (exhibit not parsed)
event screen: laya @ <revision>, questions v1, threshold fitted 2026-11-02 on 400 labelled 8-Ks;
advisory only, a flag does not remove a name from the buy list.
research output — not investment advice
```

```python
# What the port wraps (Laya's own API, from its README):
from laya import Router
router = Router()
result = router.predict(
    "We entered into a definitive agreement to be acquired by Globex for $48.00 per share in cash...",
    {"deal_pending": {"type": "noul",
                      "instructions": "Does this filing announce that the company itself agreed to be acquired?"}},
)
result["answers"]["deal_pending"]["noul"]        # probability of yes, e.g. 0.97
```

## Why

**Speed and cost of the labelling step.** 0019 §8 estimates ~60,000 risk factors for the
backfill. Through Claude that is roughly $80 (Sonnet 5) to $200 (Opus 5) before discounts,
it needs a key, and the Message Batches API it uses can take up to 24 hours to return. Laya's
published latency is 33 ms per call on a T4 GPU, with every question about one text sharing
that pass, and 121–453 ms per 4-question call on CPU or Apple MPS. At those rates the backfill is
about 2 to 8 hours on a laptop CPU, or about 35 minutes on one T4 GPU (60,000 × 33 ms) before
batching, at no cost per item and with no queue. The daily increment, a few hundred texts, takes seconds. Measuring it on our own text is
task 1 (design §6); these numbers are the vendor's.

**The buy list has no text check.** The 0031 rule buys the max in-the-money call 11 sessions
before the print and expects the implied-volatility ramp and the stock's drift into the
release. An announced cash acquisition pins the stock near the deal price and empties that
ramp. A moved earnings date shifts the whole timeline. The owners catch these by reading news
by hand. A screen over the filings the company itself made catches the same events in
seconds, with the filing cited.

**Encoder, not LLM, for a fixed label set.** A label from a closed list is a classification
problem. An encoder returns a probability for every label, runs offline, gives the same answer
for the same input and checkpoint, and costs nothing per call. An LLM is the right tool only
where the output is free text.

## What changes

- **`TextClassifier` port** in `data/text/base.py`, phrased in our own terms:
  `classify(texts, questions) -> list[Labels]`. A question is `choice`, `score`, or `yes_no`,
  with a version. Labels carry the answer, the probabilities, the model id and revision, and
  the question-set version. Laya's types never leave `data/text/adapters/laya.py`. A fake
  adapter answers from a fixture table for tests. A shared conformance suite defines the
  contract.
- **The `nlp` extra** (0019 already plans it for the local embedder) gains `laya`, so one
  torch install serves both. It stays out of `all`, so CI and the base wheel never install
  torch. Without the extra, a classifier consumer exits 3 with the install command.
- **Settings** `SOBRES_TEXT_CLASSIFIER` (`laya` | `fake` | `off`, default `off`),
  `SOBRES_TEXT_CLASSIFIER_MODEL` (repo, subfolder and pinned revision),
  `SOBRES_TEXT_CLASSIFIER_DEVICE` (`auto` | `cpu` | `cuda` | `mps`),
  `SOBRES_TEXT_CLASSIFIER_MODEL_DIR` (a local checkpoint for offline use), and
  `SOBRES_TEXT_CLASSIFIER_OFFLINE`. Doctor checks `extra:nlp` and `classifier:laya` (the
  checkpoint is present at the pinned revision and loads), each with its fix.
- **Calibrated routing.** Laya's README says its checkpoints are over-confident as released.
  So each consumer fits a per-label confidence threshold on a labelled set and keeps a label
  only at or above it. Items below it go to the LLM when a key and budget exist, and are
  otherwise `unavailable`, never defaulted to `other`.
- **One label cache.** 0019's `llm_cache` becomes a `LabelCache` repository keyed by input
  hash, labeller id and revision, and question-set version. It is in the storage conformance
  suite. Nothing already labelled is recomputed.
- **The agreement study** (design §6): before the classifier becomes 0019's default
  labeller, it is scored against hand labels and against the LLM on a held-out set, and the
  report goes in the change.
- **`--event-screen`** on `options scan-report` (and `--event-screen` in the `max-itm-call`
  backtest replay as a point-in-time filter, design §5). JSON `events` per row, a table
  column, and a WARNING-level line when a name could not be screened. The workbook template is
  unchanged.

## Non-goals

- **Speeding up quote reads.** A scan-report run spends its time on options quotes from the
  Massive provider (0025's request budget). A text classifier does not touch that path.
- **A trading signal.** The classifier never sees a price, a return or a question about
  direction, and no output has a buy or sell field. An event flag is a reason to look, not a
  sell order.
- **Fine-tuning on returns.** Same reason as 0019 §11. Fine-tuning on our labelled set is a
  later change, and only if the study shows the base checkpoint below its bar.
- **News feeds.** The screen reads the company's own 8-K filings. Paid or scraped news is out
  of scope.
- **Hosted inference** (Laya's HTTP or MCP server, a cloud GPU). sobres is local-first (0021).

## Risks

- **Accuracy on our text is unknown.** The vendor's typed-decision benchmark shows 0.766
  accuracy for the fine-tuned checkpoint against 0.362 for the base English one. A third-party
  test of the base router reported about 75% on a four-way ticket choice. Mitigation: the
  study gates the default, thresholds are fitted, and low-confidence items are routed.
- **A young dependency** with a heavy install (torch, plus an 800 MB checkpoint per model).
  Mitigation: an optional extra, a pinned revision, and a port, so another encoder is a new
  adapter.
- **Batch-shape numerics.** The README warns that batch shape can move scores slightly near a
  threshold. Mitigation: a fixed batch size, no length sorting, and the revision recorded. The
  reproducibility scenario TC4 pins this.
- **Long texts.** Accuracy varies past about 4,000 tokens. Risk factors are short. 8-Ks are
  screened per item section and per exhibit, never as one document.
