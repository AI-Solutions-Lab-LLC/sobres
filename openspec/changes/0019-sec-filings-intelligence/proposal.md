---
change: 0019-sec-filings-intelligence
milestone: asymmetric information
depends_on: [0001-foundation-data-and-cli, 0003-local-persistence, 0004-web-ui]
status: proposed
---

# 0019 — SEC filings intelligence: risk-factor change scores from EDGAR, embeddings and an LLM, as point-in-time features

## Outcome

`sobres filings` turns a company's own words into numbers that were knowable
on a given date: how much its 10-K risk factors and MD&A changed against the
prior year, what kinds of risk it added, how negative and how specific the
language became, what it filed on Form 8-K in the last 90 days, whether its
insiders traded opportunistically, and whether the SEC has an open comment
letter on it. Each number carries the filing's acceptance timestamp, so the
0018 candidate score and any other Sobres model can use it without look-ahead,
and the website shows the same table with the passages behind each score.

```
$ sobres filings score NVDA AMD MU --as-of 2026-09-18
ticker  10-K filed   rf_change  rf_added  rf_removed  mdna_change  lm_neg_delta  8k_90d  insider_opp  comment_letter
NVDA    2026-02-26   0.31       6         2           0.22         +0.4pp        3       0            no
...
available_at is the EDGAR acceptance timestamp plus the dissemination rule; every feature is computed
from filings accepted strictly before 2026-09-18 16:00 ET.
research output — not investment advice
```

This PR is the planning contract. It runs no LLM, buys nothing and claims no
predictive power; the evidence study in Wave D decides what the features are
worth.

## Why

The only durable edge available to two people with a CLI is information that is
public, free, tedious to process and slow to be priced. SEC filings are the
canonical case. The literature is specific about *where* in a filing the
information sits (see [research.md](research.md)): year-over-year **changes** in
10-K text predict returns for up to a year, with the risk-factor, MD&A,
litigation and executive-team passages most informative and no announcement
effect at the filing (Cohen, Malloy and Nguyen, "Lazy Prices", Journal of
Finance 2020); the price reaction to a 10-K scales with how much the MD&A was
modified (Brown and Tucker 2011) and with how specific the risk factors are
(Hope, Hu and Lu 2016); increases in risk disclosure raise post-filing volatility
and volume (Kravet and Muslu 2013); a finance-specific negative-word list relates
to filing returns, volume and fraud (Loughran and McDonald 2011); 8-K items carry
abnormal volume and post-filing drift (Lerman and Livnat 2010); and opportunistic
insider trades earn abnormal returns where routine ones do not (Cohen, Malloy and
Pomorski 2012). Issue #73 lists these sources; this change is the plan to build
them into features. Everything Sobres does with them must stay point-in-time and
honest about what a feature has and has not shown.

## What changes

- **An EDGAR provider** behind an owned `FilingsSource` port: the official
  `data.sec.gov` submissions, company-facts and frames APIs, the full-text search
  endpoint, the filing index and primary documents, the ticker-to-CIK map, under
  the SEC's fair-access rules (at most 10 requests per second, a declared
  `User-Agent` with a contact address, back-off on 403/429). Every filing
  carries its acceptance timestamp and the dissemination rule that turns it into
  an `available_at`.
- **Item parsing** of 10-K and 10-Q primary documents into Items 1, 1A, 1C, 7,
  7A and 9A, with Item 1A segmented into individual risk factors; Form 8-K item
  codes; Form 4 transactions; comment-letter correspondence (UPLOAD/CORRESP).
- **Pre-registered features** with known answers: document and per-factor change
  scores (bag-of-words cosine and Jaccard, replicating the Lazy Prices measures,
  plus embedding cosine), added/removed/modified factor counts, Loughran–McDonald
  tone shares and their deltas, a specificity proxy, length and readability, a
  risk taxonomy mix, 8-K counts by item, an opportunistic-insider measure and a
  comment-letter flag.
- **Embeddings** behind a `TextEmbedder` protocol (a local keyless model, the
  only planned adapter besides the test fake) and an `EmbeddingStore` port with
  a SQLite adapter; similarity math in `core/`.
- **Local retrieval** for `filings search "..." --as-of DATE` and the future
  filings agent (#69): a `VectorIndex` port whose first and only planned
  adapter is sqlite-vec inside the existing SQLite database
  ([ADR 0002](../../../docs/adr/0002-vector-store-for-filings-retrieval.md),
  accepted 2026-09-28). The port stays so another backend can be added later
  without touching `core/` or the commands.
- **An LLM step** behind a `LanguageModel` protocol, with the Anthropic SDK
  adapter as the first implementation: taxonomy classification of each risk
  factor and a "what changed this year" summary, both as structured outputs
  with a schema, run through the Message Batches API for backfills, under a
  per-run cost budget, with prompt and model versions in the manifest. The LLM
  produces labels and summaries. It never produces a recommendation.
- **An evidence study**: filing-date event study and decile portfolios on the
  0018 universe, volatility and volume around filings, pre-registered and purged;
  then the join of the surviving features into the 0018 score as declared
  components.
- **Commands** declared once in the registry — `filings sync`, `show`, `diff`,
  `risk`, `score`, `events`, `insiders`, `letters`, `study`, `embed` — with the
  API routes and UI views the registry derives, and settings and doctor checks
  for the SEC contact address, the embedding backend, the Anthropic key and the
  cost budget.

## Existing foundations

Inspected base: `main` at `60f123a` plus the 0018 planning revision on this
branch. Reuse: the provider and cache pattern of `data/*_provider.py`; the
storage port and migrations (0003); `core/factors.py` and `core/regression.py`
for the event-study regressions; `core/conventions.py` for annualization; the
registry, settings and doctor registries; the 0018 `UniverseSource`,
`FeatureSnapshot` and score-component contract. 0007's fundamentals remain the
numeric layer; this change adds the text layer beside it.

## Non-goals

No cloud infrastructure: sobres is local-CLI-first (owner decision
2026-09-28, #113), so nothing here plans for Google Cloud, a managed vector
database or a hosted profile. The Anthropic API call in Wave C is a remote API
called from the local CLI with a key in the `0600` config file, not
infrastructure Sobres runs. No trading, no recommendation and no "AI stock pick": the LLM labels and
summarizes disclosed text and nothing else. No scraping of sources other than
SEC-published records (filings are U.S. government records and free to
redistribute; third-party filing APIs are out of scope). No real-time filing
alerts. No earnings-call transcripts (not on EDGAR; licensed). No 13F/N-PORT,
federal contracts, patents or enforcement databases in this change — #73 parks
them as later candidates. No fine-tuning of models. No claim that any feature
predicts returns until the Wave D study says so, with its sample size.

## Risks

Look-ahead through filing dates: the filing date is not the availability time;
the acceptance timestamp and the after-hours dissemination rule are, and a test
proves the adapter uses them. Parsing variance: item headings differ across
filers and years, so the parser reports what it could not find rather than
returning an empty section as "no risk factors". LLM non-determinism and cost:
outputs are cached by content hash, the model and prompt version are pinned in
the manifest, and a budget stops a run. The Loughran–McDonald word lists have
their own license terms to record before use. The universe is small, so the
event study's power is limited; the report states event counts beside every
estimate. Local retrieval has limits: sqlite-vec is single-machine
and its search is brute force, which is fast enough at the planned corpus
(roughly 200–500k chunks, under 1.5 GB of vectors) but would need another
adapter well past it.

## Reading order

1. [Research: which parts of a filing move prices](research.md)
2. [Design](design.md)
3. [Spec](specs/sec-filings/spec.md) and [tasks](tasks.md)
