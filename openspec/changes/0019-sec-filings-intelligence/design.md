# Design — SEC filings intelligence

All thresholds are proposed, versioned defaults to freeze before the Wave D
study. The capability spec is the acceptance contract.

## 1. Boundary

```
core/filings/
  items.py        item boundary detection and risk-factor segmentation (pure text → structures)
  features.py     change scores, tone shares, specificity, readability, taxonomy mix, 8-K/insider/letter features
  similarity.py   cosine, Jaccard, per-factor matching (Hungarian on similarity), added/removed/modified
  study.py        filing-date event study, decile portfolios, purged regressions, drift windows
data/filings/
  base.py         FilingsSource, TextEmbedder, LanguageModel ports; owned models; capability declarations
  edgar.py        the SEC EDGAR adapter (httpx, fair-access throttle, User-Agent, back-off)
  fixtures.py     recorded payloads (public records; committed verbatim with accession numbers)
  embedders/      local (sentence-transformers, `[nlp]` extra), fake
  vectors/        VectorIndex port for retrieval; adapters sqlite-vec (in the SQLite database), fake; see ADR 0002
  llm/            anthropic.py (official SDK), fake.py; prompt files versioned beside them
data/storage/base.py     FilingRecord, FilingSection, RiskFactor, FeatureRow, EmbeddingStore, LlmCache
data/storage/adapters/   migration v4 (filings, sections, risk_factors, embeddings, llm_cache, filing_features)
cli/commands/filings.py  handlers: fetch → core → persist; rendering
```

`core/` sees text, vectors and frames; never a URL, a model name or a key. The
LLM and the embedder are ports; their library types stay in the adapters.
For the **change scores**, vectors are float32 blobs in the SQLite store behind
`EmbeddingStore`; each company is compared only with its own prior filing and
similarity runs in numpy. **Retrieval** over the whole corpus ("what did this
company say about X, as of a date") is a different workload and goes through a
`VectorIndex` port whose adapter is chosen per
[ADR 0002](../../../docs/adr/0002-vector-store-for-filings-retrieval.md):
sqlite-vec, a virtual table inside the same SQLite database file, accepted
2026-09-28 for the local-first phase. Every adapter passes one conformance
suite, including the mandatory `available_at <= as_of` filter and the refusal
to query an index built with a different embedder, so a second backend is a new
file under `data/filings/vectors/` and nothing else.

The limits are stated, not hidden. sqlite-vec runs on one machine and one
database file, with no server and no replication. Its `vec0` search is brute
force (exact k-nearest-neighbour over every stored vector, filtered by
`available_at`); at the planned corpus of roughly 200–500k chunks at 384–768
dimensions, under 1.5 GB of float32 vectors, a query scans the table in
about a second on a laptop when the pages are cached (longer from a cold disk),
which is enough for a CLI and a local agent. Task B6 measures this on the
full corpus before it closes.
Past a few million chunks, or for concurrent users, it would need an ANN index
or another backend behind the same port. The vectors live in the database the
user already backs up; `cache clear` does not touch them.

## 2. Point-in-time model

A filing has `filed_date`, `acceptance_at` (UTC, from the submissions API) and
`available_at`, computed by the adapter as: `acceptance_at` if accepted between
06:00 and 17:30 ET on a business day, otherwise 06:00 ET on the next business
day. A feature derived from a filing inherits the latest `available_at` of its
inputs. A decision at the close of session `d` may use only features whose
`available_at` is strictly before that close. This rule is enforced in
`core.filings.features.as_of()` and proven by SF2. The verification of the
dissemination rule against the SEC's published schedule is human task H1 of this
change; until it closes, `available_at` uses the conservative next-morning rule
for every after-hours acceptance.

Identity is CIK, not ticker; the ticker map is resolved as of the run and the
CIK is stored. Amendments (10-K/A) create a new version of the same period; the
original stays what was known before the amendment's `available_at`.

## 3. Item parsing

The parser works on the primary document (HTML, or plain text for old filings)
converted to text with block structure preserved. It finds item boundaries by
matching the table of contents against body headings (`Item 1A.`, `Risk
Factors`, and their variants) and takes the last matching heading before the
next item as the start. Item 1A is segmented into risk factors on emphasized
paragraph headings (bold, italic, underlined or all-caps sentences that end
without a period), with a fallback to paragraph groups when a filer uses none;
the method used is recorded per filing. Parsing failures are results, not
exceptions: a section is `found`, `empty` (the filer says "not applicable"),
`not_found` or `ambiguous`, and no feature is computed from anything but
`found`. 10-Q Part II Item 1A updates are parsed the same way and labelled
interim. Item 1C (cybersecurity, from fiscal 2023) is parsed as a section
without factor segmentation.

## 4. Features (pre-registered; versioned as `filings-features-v1`)

Every feature is a difference or a count with its input filings named. Text is
normalized once (lowercase, punctuation stripped, numbers kept, stop words kept
for Jaccard, removed for cosine), and the normalization version is in the
manifest.

| Feature | Definition | Known answer in the spec |
|---|---|---|
| `doc_change`, `rf_change`, `mdna_change` | `1 − cosine(tf(this), tf(prior))` on the section's term-frequency vectors, and `1 − Jaccard(terms)`; both reported, as in Lazy Prices | SF6 |
| `rf_embed_change` | `1 − cosine(embed(this), embed(prior))` on section embeddings; per-factor version below | SF9 |
| `rf_added`, `rf_removed`, `rf_modified`, `rf_unchanged` | Match this year's factors to last year's by maximum embedding similarity (one-to-one, Hungarian); unmatched this year = added; unmatched last year = removed; matched with similarity below 0.85 = modified | SF7 |
| `rf_count`, `rf_words`, `rf_sentences` and their deltas | Counts on the found section | SF6 |
| `lm_negative`, `lm_uncertainty`, `lm_litigious`, `lm_constraining` and `_delta` | Share of words in each Loughran–McDonald list; the list version and license recorded | SF8 |
| `rf_specificity` | Share of sentences containing a number, a date, a proper noun or a named product/entity (spaCy NER when the `[nlp]` extra is present, a capitalized-token proxy otherwise, method recorded) | SF8 |
| `doc_size`, `fog` | Primary document bytes; Gunning fog index | SF8 |
| `rf_taxonomy_mix`, `rf_taxonomy_shift` | Share of factors per class {financial, tax, legal-regulatory, systematic-macro, idiosyncratic-operational, cyber-technology, other}; L1 distance from prior year | SF11 |
| `rf_industry_distance` | `1 − cosine` between the company's Item 1A and the centroid of its SIC-2 peers' Item 1A for the same fiscal year | SF6 |
| `8k_count_30d`, `8k_count_90d`, `8k_item_<code>` | Counts of 8-K filings and per-item flags with `available_at` inside the window | SF14 |
| `insider_opp_net_90d` | Net opportunistic buys minus sells (shares, value) by insiders classified per Cohen–Malloy–Pomorski: an insider with trades in the same calendar month in each of the prior three years is routine; others opportunistic | SF15 |
| `comment_letter_open`, `comment_letter_topic` | An UPLOAD without a closing letter in the last 180 days; topic from the LLM classifier over a fixed list | SF16 |

## 5. Embeddings

`TextEmbedder.embed(texts) -> float32[n, d]` with a declared `model_id`,
`revision`, `dimension` and `max_tokens`. Adapters: `local` (a pinned
sentence-transformers model in the optional `[nlp]` extra; keyless; the
default and the only real adapter planned), `fake` (deterministic hash
embeddings for tests). A remote embedding API could be added later as another
adapter; none is planned.
Embeddings are stored with their model id and revision; a feature computed from
two different embedding models is refused, never silently compared. Chunks
longer than `max_tokens` are split on sentence boundaries and mean-pooled, and
the manifest says so.

## 6. The LLM step

`LanguageModel.classify(items, schema) -> list[dict]` and `summarize_change(prior,
current, schema) -> dict`, with the model id, prompt version, input hash,
output hash, token usage and cost recorded per call in `llm_cache`. The first
adapter uses the official Anthropic Python SDK with `claude-opus-5` as the
declared default (a setting; `claude-sonnet-5` and `claude-haiku-4-5` are
allowed values for cost runs and are recorded in the manifest), adaptive
thinking, `output_config.format` with the JSON schema of the result so the
answer validates before it is stored, prompt caching on the fixed instruction
prefix, and the Message Batches API for any run over 100 calls. The `refusal`
stop reason is handled as `unavailable` for that item. A run has a USD budget
(`SOBRES_FILINGS_LLM_BUDGET_USD`, default 5) computed from the models' list
prices and token counts before submission; exceeding it stops the run with
the items covered. A cached result is never recomputed for the same input hash,
model id and prompt version. Prompts live in `data/filings/llm/prompts/` and
are versioned; a prompt change is a feature-version change.

Two tasks only:

1. **Classify** each risk factor into the taxonomy of section 4, with a one-line
   rationale, and flag whether it is company-specific or boilerplate.
2. **Summarize the change** between a matched prior and current factor, or
   describe an added or removed factor, in one sentence each, quoting the
   passage.

The LLM never sees a price, a ticker's returns or a question about direction.
Its outputs are features and display text.

## 7. Evidence study (Wave D)

Universe: the 0018 universe (technology plus the recorded diversifier, $5B–$200B)
for every 10-K available since 2019, with the pre-regime years as training and
the regime window as the held-out block, mirroring 0018 C3. For each 10-K:
cumulative abnormal returns against the sector proxy over [0, +1], [+2, +20],
[+2, +60] and [+2, +252] sessions from `available_at`; abnormal volume and
realized volatility in [−20, −1] versus [+1, +20]; decile portfolios of
`rf_change` and `mdna_change` rebalanced at each filing; Newey–West standard
errors; event counts beside every estimate; the whole pre-registered feature list
reported, including the ones that show nothing. Features that survive the
training block with a stable sign are proposed as 0018 score components and
enter as pre-registered components in the next 0018 score version; the join
uses `available_at` and the 0018 entry cutoff. No feature enters 0018 from a
finding on the held-out block.

## 8. Compute and cost

| Item | Estimate |
|---|---|
| EDGAR requests, backfill | ~250 companies × (submissions + ~30 filings/year × 6 years) ≈ 50,000 requests; at 10 per second under an hour and a half |
| Text volume | Item 1A ≈ 15–25k words per 10-K; ~1,500 filings ≈ 30M words |
| Embeddings, local | ~60,000 factors and sections; minutes on a laptop CPU |
| LLM classification, backfill | ~60,000 factors × ~400 input tokens ≈ 24M input tokens and ~3M output; roughly $200 at Opus 5 list prices before the 50% batch discount and caching, roughly $80 on Sonnet 5; the budget setting caps each run |
| Daily incremental | new 8-K, Form 4 and 10-Q/10-K filings for the universe: hundreds of requests, a handful of LLM calls |
| Storage | text and vectors for the universe ≈ 1–2 GB in the local SQLite file, vectors included |

Everything runs on the user's machine. The backfill is one long local run;
the incremental sync appends, and never runs the LLM on more than the new
filings. Scheduling it is the user's choice (cron, launchd); Sobres ships no
hosted job.

## 9. Commands

| Command | Does |
|---|---|
| `filings sync TICKERS… [--forms 10-K 10-Q 8-K 4] [--since 2019-01-01]` | Fetch submissions and primary documents under the request budget; parse items; store |
| `filings show TICKER --form 10-K --fy 2025 --item 1A` | The parsed section with factor boundaries and the parse status |
| `filings diff TICKER --item 1A --fy 2024 2025` | Added, removed, modified factors with similarities and, when the LLM ran, the one-line change summaries |
| `filings risk TICKER [--fy]` | Taxonomy mix, specificity, tone shares, boilerplate share |
| `filings score TICKERS… --as-of DATE` | The feature table of section 4 as of a date, with `available_at` per feature |
| `filings events TICKER --since DATE` | 8-K items with acceptance and availability times |
| `filings insiders TICKER --since DATE` | Form 4 transactions with routine/opportunistic labels |
| `filings letters TICKER` | Comment-letter threads and status |
| `filings embed [--model local]` | Backfill embeddings for stored sections and load the retrieval index |
| `filings search "<query>" [--tickers …] [--as-of DATE] [--k 10]` | Passages from the retrieval index with accession, item, `available_at` and score; the same call the future filings agent (#69) and the local web UI use |
| `filings study --universe … --from --to [--training pre-regime]` | The Wave D study; `long_running` |

All registry declarations with table/json/csv, the research label on report
output, `--as-of` validated as a date not in the future, and the local web UI
showing the read commands and views.

## 10. Settings and doctor

`SOBRES_SEC_CONTACT_EMAIL` (required by the EDGAR provider; not secret; the
User-Agent is `sobres/<version> (<email>)`), `SOBRES_FILINGS_EMBEDDER`
(`local`|`fake`), `SOBRES_ANTHROPIC_API_KEY` (secret; alias
`ANTHROPIC_API_KEY`), `SOBRES_FILINGS_LLM_MODEL` (default `claude-opus-5`),
`SOBRES_FILINGS_LLM_BUDGET_USD` (default 5), `SOBRES_FILINGS_REQUEST_BUDGET`
(default 5,000 per run) and `SOBRES_VECTOR_INDEX` (`sqlite`, the only value
for now; the setting exists so a later adapter is a new value, not a new
setting). Secrets live in the local `0600` config file. Doctor checks:
`provider:edgar` (reachability and the User-Agent set), `provider:anthropic`
(key present; a one-token live check with consent), `extra:nlp` (the local
embedder installed when selected), `extra:vectors` (the sqlite-vec extension loads),
and the budget settings parse.

## 11. Rejected

- A vector database **for the change scores**: a second store for a corpus numpy
  handles. Retrieval is the separate workload that ADR 0002 decides.
- Any cloud or hosted vector database for retrieval (Pinecone, Firestore vector
  search, Vertex AI Vector Search and the others scored in ADR 0002): not
  planned while sobres is local-CLI-first (#113). The `VectorIndex` port keeps
  the door open; nothing in this change depends on one.
- Cloud embeddings (Vertex AI) and a hosted daily job: not planned, same reason.
- Fine-tuning a classifier on returns: the point is a stable, explainable label,
  and the sample is too small to fine-tune against outcomes without overfitting.
- Third-party filing APIs as the primary source: paid, and the official API is
  sufficient; they can be adapters later.
- Letting the LLM read prices or produce a buy/sell view: it would turn a
  labeller into an unaudited model and break the honesty rules.
