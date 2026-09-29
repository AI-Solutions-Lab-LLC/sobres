# Tasks — 0019 SEC filings intelligence

Planning only; every task unchecked except H4, which ADR 0002 records. Each names the test that proves it. Test
paths are planned locations. Wave A needs no key of any kind; Wave C needs an
Anthropic key; Wave D needs the 0018 universe and price data.

## Human-gated

- [ ] **H1 — dissemination rule.** Verify EDGAR's after-hours dissemination
  schedule against the SEC's published rules and record it in `design.md`
  section 2; until then the conservative next-morning rule stands. Blocks D1.
- [ ] **H2 — Loughran–McDonald word lists.** Record the license terms for the
  master dictionary and whether our use is permitted; if not, substitute a
  permitted list and note the change. Blocks B2.
- [x] **H4 — vector store decision.** Decided 2026-09-28: sqlite-vec inside the
  local SQLite database, recorded in ADR 0002; #93 closes when this merges.
- [ ] **H3 — Anthropic key and budget.** Create the key, store it in the local
  `0600` config file through `sobres config`, set the per-run budget. Blocks C1.

## Wave A — EDGAR provider and parsing (keyless)

- [ ] **A1. Port and models.** `FilingsSource`, `FilingRecord`, `FilingSection`,
  `RiskFactor`, capability declaration; ticker→CIK map. → `tests/data/test_filings_contracts.py`
- [ ] **A2. EDGAR adapter.** Submissions (with paged history), filing index and
  primary document fetch, full-text search, throttle at 10 requests per second,
  User-Agent, back-off, recorded fixtures by accession number.
  → `tests/data/test_edgar_provider.py` (SF1, SF3)
- [ ] **A3. Availability.** `acceptance_at` → `available_at`; amendments as new
  versions. → `tests/core/test_filings_availability.py` (SF2, SF4)
- [ ] **A4. Item parser.** Boundaries for Items 1, 1A, 1C, 7, 7A, 9A and 10-Q
  Part II 1A; risk-factor segmentation; statuses.
  → `tests/core/test_filings_items.py` (SF5) with three recorded fixtures
- [ ] **A5. Storage.** Migration v4; repositories; `cache clear` preserves them;
  conformance suite entries. → `tests/data/test_filings_storage.py`
- [ ] **A6. Settings and doctor.** `SOBRES_SEC_CONTACT_EMAIL`, request budget,
  `provider:edgar` check. → `tests/cli/test_doctor.py::test_every_setting_and_provider_has_a_check`
- [ ] **A7. `filings sync|show`.** Registry declarations, handlers, formats.
  → `tests/cli/test_filings.py`, `tests/api/test_parity.py`

## Wave B — features (keyless)

- [ ] **B1. Similarity.** TF cosine, Jaccard, one-to-one factor matching,
  added/removed/modified. → `tests/core/test_filings_similarity.py` (SF6, SF7)
- [ ] **B2. Tone, specificity, readability, counts and deltas.**
  → `tests/core/test_filings_features.py` (SF8)
- [ ] **B3. Embedder port, fake and local adapters, chunking, store.**
  → `tests/data/test_embedders.py` (SF9, SF10)
- [ ] **B4. 8-K, Form 4 and comment-letter features.**
  → `tests/core/test_filings_events.py` (SF14, SF15, SF16)
- [ ] **B5. `filings diff|risk|score|events|insiders|letters|embed`.**
  → `tests/cli/test_filings.py` (SF20, SF21)
- [ ] **B6. Retrieval index.** `VectorIndex` port, sqlite-vec adapter inside the
  existing SQLite database, fake; conformance suite with the `as_of` filter and
  the embedder-mismatch refusal; `filings search`; `extra:vectors` doctor check
  (sqlite-vec loadable); record query latency on the full corpus in the
  design's section 1.
  → `tests/data/test_vector_index.py` (SF22), `tests/cli/test_filings.py::test_search_respects_as_of`

## Wave C — the LLM step

- [ ] **C1. `LanguageModel` port, fake adapter, Anthropic adapter** with
  structured outputs, prompt caching, batches, refusal handling, cache table,
  budget. → `tests/data/test_llm_adapter.py` (SF11, SF12, SF13) with recorded responses
- [ ] **C2. Taxonomy prompt v1 and change-summary prompt v1**, versioned files;
  `filings risk` and `filings diff` show labels and summaries.
  → `tests/cli/test_filings.py::test_llm_labels_are_displayed_with_versions`

## Wave D — evidence and the 0018 join

- [ ] **D1. Event study core.** CAR windows, abnormal volume and volatility,
  deciles, Newey–West, purging, pre-registration manifest.
  → `tests/core/test_filings_study.py` (SF17, SF18)
- [ ] **D2. `filings study`** command and report. → `tests/cli/test_filings.py::test_study_report_lists_every_registered_feature`
- [ ] **D3. Run the study** on the 0018 universe with pre-regime training and the
  regime held out; publish the report including null results.
- [ ] **D4. Propose surviving features as 0018 score components** in a new score
  version; `available_at` join at the entry cutoff. → `tests/core/test_options_score.py::test_filings_components_respect_available_at` (SF19)

## Wave E — local web UI

- [ ] **E1. Views** in the local web UI for score table, diff with quoted
  passages, risk taxonomy, events and insiders; the research label.
  → `tests/ui/test_frontend_source.py`
- [ ] **E2. Incremental sync.** `filings sync --since-last` fetches only new
  filings for the universe under the request and LLM budgets, run by hand or
  from the user's own scheduler (cron, launchd).
  → `tests/cli/test_filings.py::test_sync_since_last_fetches_only_new_filings`
- [ ] **E3. Home page and INSTALLATION.md** updated when the commands ship; the
  roadmap entry moves to "what ships today". → `tests/ui/test_site_source.py`
