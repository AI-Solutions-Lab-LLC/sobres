# sec-filings — delta (0019)

## ADDED Requirements

### Requirement: EDGAR access under the fair-access policy

Filings SHALL be read only from the SEC's published endpoints through an owned
`FilingsSource` port, at no more than 10 requests per second in total, with a
`User-Agent` naming the application and a configured contact address, and with
back-off on 403 and 429 responses.

#### Scenario: SF1 Throttle and User-Agent
- **WHEN** the EDGAR adapter issues 25 requests
- **THEN** no one-second window SHALL contain more than 10 of them, every request SHALL carry `User-Agent: sobres/<version> (<contact email>)`
- **AND** a missing `SOBRES_SEC_CONTACT_EMAIL` SHALL exit 3 naming the setting before any request is sent

#### Scenario: SF3 Recorded public records as fixtures
- **WHEN** the offline suite runs
- **THEN** every EDGAR payload SHALL come from committed fixtures identified by accession number, with no network access
- **AND** a fixture SHALL be verbatim SEC content, never edited to make a parser pass

### Requirement: Point-in-time availability

Every filing SHALL carry `filed_date`, `acceptance_at` and a derived
`available_at`; every feature SHALL inherit the latest `available_at` of its
inputs; a decision as of a session close SHALL use only features available
strictly before it.

#### Scenario: SF2 Acceptance after hours is available next morning
- **WHEN** a 10-K is accepted at 2026-02-26 18:42 ET
- **THEN** its `filed_date` SHALL be 2026-02-27 and its `available_at` SHALL be 2026-02-27 06:00 ET
- **AND** `filings score --as-of 2026-02-26` SHALL exclude it and `--as-of 2026-02-27` SHALL include it

#### Scenario: SF4 Amendment does not rewrite the past
- **WHEN** a 10-K/A is accepted three months after the original
- **THEN** features as of any date before the amendment's `available_at` SHALL be computed from the original
- **AND** the amended version SHALL be a new record with its own `available_at`, never an overwrite

### Requirement: Item parsing reports what it found

The parser SHALL locate Items 1, 1A, 1C, 7, 7A and 9A of a 10-K and Part II
Item 1A of a 10-Q, segment Item 1A into risk factors, and record per section a
status of `found`, `empty`, `not_found` or `ambiguous`. No feature SHALL be
computed from a section that is not `found`.

#### Scenario: SF5 Risk factors segmented from a recorded 10-K
- **WHEN** the recorded fixture 10-K with a bold-heading Item 1A is parsed
- **THEN** the number of risk factors SHALL equal the hand-counted number in the fixture's manifest, and each factor SHALL start with its heading text
- **AND** a fixture whose filer writes "Not applicable" under Item 1A SHALL yield status `empty` with zero factors, and a fixture with no Item 1A heading SHALL yield `not_found`, neither producing a change score

### Requirement: Pre-registered text features with known answers

Features SHALL be computed as differences against the same company's prior
filing of the same form, with the normalization version, word-list version and
method recorded, and SHALL match hand-computed answers.

#### Scenario: SF6 Cosine and Jaccard change
- **WHEN** the prior section is "supply chain risk rises" and the current section is "supply chain risk rises sharply"
- **THEN** the Jaccard change SHALL be 0.2 (four shared terms of five) and the term-frequency cosine change SHALL be `1 − 4/√20` ≈ 0.1056
- **AND** the same texts embedded with the fake embedder SHALL give an embedding change strictly between 0 and 1 that is identical on every run

#### Scenario: SF7 Added, removed and modified factors
- **WHEN** last year had factors A, B, C and this year has A (identical), B′ (similarity 0.80 to B) and D (no match above 0.85)
- **THEN** the counts SHALL be added 1 (D), removed 1 (C), modified 1 (B→B′), unchanged 1 (A)
- **AND** the matching SHALL be one-to-one and SHALL not match D to C merely because both are unmatched

#### Scenario: SF8 Tone, specificity and readability
- **WHEN** a section of 100 words contains 6 Loughran–McDonald negative words and 2 uncertainty words, and 3 of its 10 sentences contain a number or a date
- **THEN** `lm_negative` SHALL be 0.06, `lm_uncertainty` 0.02 and `rf_specificity` 0.3
- **AND** the delta features SHALL be these values minus the prior filing's, with the word-list version and license recorded in the manifest

### Requirement: Embeddings behind a port

Embeddings SHALL be produced by a `TextEmbedder` with a declared model id,
revision and dimension, stored with those attributes, and never compared across
models.

#### Scenario: SF9 Local keyless default, no cross-model comparison
- **WHEN** `SOBRES_FILINGS_EMBEDDER` is unset
- **THEN** the local keyless embedder SHALL be used when the `[nlp]` extra is installed, and otherwise the command SHALL exit 3 with the install hint
- **AND** a change score between a section embedded with one model and a section embedded with another SHALL be refused as a usage error naming both models

#### Scenario: SF10 Long sections are chunked and pooled
- **WHEN** a section exceeds the embedder's maximum tokens
- **THEN** it SHALL be split on sentence boundaries, embedded per chunk and mean-pooled
- **AND** the manifest SHALL record the chunk count and the pooling method

### Requirement: The LLM labels and summarizes, never recommends

The LLM step SHALL run behind a `LanguageModel` port with a pinned model id and
prompt version, SHALL return schema-validated structured output, SHALL cache by
input hash, SHALL stop at a USD budget, and SHALL never receive prices or return
a directional view.

#### Scenario: SF11 Taxonomy classification with a schema
- **WHEN** a risk factor about a pending patent lawsuit is classified
- **THEN** the result SHALL validate against the taxonomy schema, carry class `legal-regulatory`, a one-line rationale and a boilerplate flag
- **AND** a response that fails schema validation or ends with the `refusal` stop reason SHALL mark the item `unavailable`, never default it to `other`

#### Scenario: SF12 Cache, budget and batch
- **WHEN** a backfill would send 5,000 classifications at a projected cost above `SOBRES_FILINGS_LLM_BUDGET_USD`
- **THEN** the run SHALL stop before submission naming the projected cost and the budget, and a rerun with a raised budget SHALL use the Message Batches API and SHALL not resend any item whose input hash, model id and prompt version are cached
- **AND** every call SHALL record model id, prompt version, token usage and cost in the manifest

#### Scenario: SF13 No prices, no picks, no secrets
- **WHEN** any prompt is assembled
- **THEN** it SHALL contain no price, return, ticker performance or question about direction, and the output schema SHALL contain no field for a recommendation
- **AND** a dummy API key SHALL appear nowhere in results, logs, traces or manifests at any log level

### Requirement: Event, insider and comment-letter features

8-K items, Form 4 transactions and comment-letter correspondence SHALL be
features with `available_at`, classified by fixed rules.

#### Scenario: SF14 8-K items in a window
- **WHEN** a company filed 8-Ks with items 2.02, 5.02 and 4.02 in the 90 sessions before the as-of date, the last accepted after hours the previous evening
- **THEN** `8k_count_90d` SHALL be 3, `8k_item_4_02` SHALL be true, and the after-hours filing SHALL count only from its next-morning `available_at`

#### Scenario: SF15 Routine versus opportunistic insiders
- **WHEN** an insider sold in March of each of the prior three years and sells again in March, and another insider with no such pattern buys in July
- **THEN** the March sale SHALL be labelled routine and excluded from `insider_opp_net_90d`, and the July buy SHALL be labelled opportunistic and included
- **AND** an insider with fewer than three years of history SHALL be `unclassified`, not opportunistic by default

#### Scenario: SF16 Open comment letter
- **WHEN** an UPLOAD letter exists within 180 days and no closing letter follows
- **THEN** `comment_letter_open` SHALL be true with the letter's `available_at` and a topic from the fixed list
- **AND** a thread closed by a later letter SHALL be false as of any date after the closing letter's `available_at`

### Requirement: Evidence before use

No filings feature SHALL enter the 0018 score or any recommendation until the
pre-registered study has run on the training block and the surviving features
are recorded as components of a new score version.

#### Scenario: SF17 Filing-date event study with known answer
- **WHEN** abnormal returns of +1%, −2%, +0.5% follow a filing on sessions +2, +3, +4 against the sector proxy
- **THEN** the cumulative abnormal return over [+2, +4] SHALL be −0.5% (arithmetic) with the compounded figure reported beside it
- **AND** every estimate in the report SHALL carry its event count and a Newey–West standard error

#### Scenario: SF18 Pre-registration and purging
- **WHEN** the study runs
- **THEN** the feature list, windows, deciles and training/held-out split SHALL be read from a manifest frozen before the run, features SHALL be joined to returns by `available_at`, and overlapping event windows SHALL be purged from the held-out block
- **AND** every feature in the manifest SHALL appear in the report, including those with no effect

#### Scenario: SF19 Joining into the 0018 score
- **WHEN** a feature survives the training block with a stable sign
- **THEN** it SHALL be proposed as a component of a new 0018 score version with its direction, and the 0018 candidate row SHALL show its value and `available_at`
- **AND** a feature whose `available_at` is after the 0018 entry cutoff SHALL be `unavailable` for that candidate, never filled from a later filing

### Requirement: Surfaces and provenance

Filings commands SHALL be registry declarations with the derived routes and
views; report output SHALL carry the research label; every figure SHALL name
the filings and versions it came from.

#### Scenario: SF20 One declaration, three surfaces
- **WHEN** `filings score` is registered
- **THEN** the parity suite SHALL find its route, schema and view, and the CLI, API and website SHALL show identical values for the same as-of date
- **AND** the table format SHALL carry the research disclaimer while json and csv SHALL not

#### Scenario: SF21 Provenance on every number
- **WHEN** any feature is displayed
- **THEN** it SHALL link the accession numbers of the filings it was computed from, the feature version, the embedder model id and, where the LLM ran, the model id and prompt version
- **AND** the website SHALL show the quoted passages behind an added, removed or modified factor

### Requirement: Point-in-time retrieval behind a port

Semantic retrieval over the filings corpus SHALL go through a `VectorIndex`
port with a mandatory as-of filter, SHALL run entirely on the user's machine
through the sqlite-vec adapter stored inside the existing SQLite database, and
SHALL admit a later adapter without any change outside `data/filings/vectors/`.

#### Scenario: SF22 Retrieval never returns a passage that was not yet public
- **WHEN** `filings search "export controls" --tickers NVDA --as-of 2026-02-26` runs against an index holding a 10-K accepted at 18:42 ET that day and an earlier 10-Q
- **THEN** only passages from the 10-Q SHALL be returned, each with its accession, item, `available_at` and score, and the same query `--as-of 2026-02-27` SHALL include the 10-K
- **AND** the sqlite-vec and fake adapters SHALL pass the same conformance suite, and a query against an index built with a different embedder SHALL be refused naming both models

#### Scenario: SF23 Retrieval needs no network and no second store
- **WHEN** `filings embed` and then `filings search` run with the network disabled after `filings sync`
- **THEN** both SHALL succeed using only the local embedder and the sqlite-vec table inside the SQLite file named by `SOBRES_DB_URL`
- **AND** no other file, directory or service SHALL be created or contacted, and `cache clear` SHALL leave the vectors in place
