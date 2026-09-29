# ADR 0002: Vector store for SEC filings retrieval

**Status: Accepted (2026-09-28): sqlite-vec, local, for the local-first phase.**
Proposed 20 September 2026 with a Pinecone recommendation; decided 28 September
2026 by the owner. Issue #93 is the decision issue and can close when this
merges.

## Decision

Filings retrieval (`filings search "..." --as-of DATE` and the future filings
agent, #69) uses **sqlite-vec inside the existing SQLite database**, behind the
`VectorIndex` port.

Why:

- **The owner's local-first decision (#113).** sobres is built as a local CLI
  first, with no Google Cloud, no hosted profile and no hosted SaaS vector
  database. That removes Pinecone, Firestore, LanceDB on GCS and every Vertex
  option from the running, since each needs a cloud account, a service or a key
  the local CLI should not require. The shipped cloud code was removed in 2.0.0
  (#114).
- **It already scored well on the criteria that remain.** In the table below
  sqlite-vec scored 5 on cost ($0), 4 on efficiency and 4 on ease of use; its
  low total came from "Google Cloud integration" (1), a criterion the owner has
  now dropped. It lives inside our own SQLite file: no new store, no new
  vendor, no secret, and the offline test suite gets a real index.
- **Its limits are acceptable at our size.** It is single-machine and
  single-file, with no server or replication. Its `vec0` query is brute force
  (exact k-nearest-neighbour), which suits the planned ~200–500k chunks and
  under 1.5 GB of vectors for one user, and would not suit millions of chunks
  or many concurrent users. The 0019 design records the measured latency.

What stays open: the `VectorIndex` port and its conformance suite are kept, so
Pinecone, Firestore vector search or LanceDB can be added later as one new
adapter if sobres ever needs a hosted or larger index. None is planned.

The sections below are the 20 September analysis, kept as history. Its
recommendation of Pinecone for a hosted profile is superseded by the decision
above; its references to a hosted profile, `sobres secrets set` and the 0018
hosting plan describe a direction that was dropped.

---

Original note (20 September 2026): owner's stated lean at the time: Pinecone.
Prices below were read from vendor pages and third-party summaries on this date
and are quoted as list prices at our scale; every one must be re-checked at
purchase. This ADR recommends; it buys nothing and provisions nothing.

## Context

Change 0019 (`openspec/changes/0019-sec-filings-intelligence/`) has two
different vector workloads, and the decision here is about only one of them.

| Workload | Shape | Where it runs | Needs a vector database? |
|---|---|---|---|
| **Change scores** — year-over-year similarity of a company's Item 1A and MD&A, and one-to-one risk-factor matching | A few hundred vectors per company per year, compared only against the same company's prior filing | `core/filings/similarity.py`, numpy over float32 blobs in SQLite | **No.** Stays as designed. |
| **Retrieval** — "what did NVDA say about export controls, as of last March?" for the ADK agent (#69), the website, and `filings search` | The whole corpus, ~200–500k chunks, filtered by company, form, item and `available_at`, top-k by similarity | A `VectorIndex` port with an adapter | **Yes.** This ADR. |

Sizing for the retrieval index, from the 0019 design §8: ~250 companies × 6
years × (10-K Items 1A and 7 plus 10-Q updates and 8-K bodies) chunked at
~500 tokens ≈ 200–500k chunks; at 768 dimensions in float32 that is 0.6–1.5 GB
of vectors plus metadata. Load: two users and one daily job; tens of queries a
day; a few thousand upserts a day after the one-time backfill; latency of a
second is fine. Every query must be filterable by `available_at <= as_of` so a
retrieval "as of" a past date never returns a passage that was not yet public
(the same point-in-time rule as every other 0019 feature).

The owner's priorities, in order: **cost, efficiency, ease of use, integration
with Google ADK, integration with Google Cloud.** The hosted profile is Cloud
Run + Firestore + Cloud Storage in the owner's project (0018 `hosting.md`); the
local CLI must keep working with no cloud at all.

## What "ADK integration" actually means

ADK ships two retrieval tools that talk to Google services natively:
`VertexAiSearchTool` (Agent Search data stores) and `VertexAiRagRetrieval`
(RAG Engine corpora). Every other vector store — Pinecone, Firestore, Qdrant,
LanceDB, sqlite-vec — is reached through an ADK `FunctionTool`, which is an
ordinary Python function with a docstring; ADK generates the tool schema from
its signature. For a repository that already hides every provider behind a
`Protocol`, that is the natural shape anyway: the tool calls `VectorIndex.query`
and never knows the vendor. So "ADK integration" separates the options into
*native* (the two Google services, with their own pricing and lock-in) and
*one function tool away* (everything else, all equal). It does not favour one
third-party store over another.

## Options

| Option | List cost at our scale | Notes |
|---|---|---|
| **Pinecone Serverless** | Starter **$0** (2 GB storage, 2M write units and 1M read units per month, 5 indexes); Standard **$50/month minimum** ($0.33/GB-month, $2 per 1M write units, $8.25 per 1M read units); egress $0.10/GB since mid-2026 | Fully managed; namespaces per environment; metadata filters including numeric ranges (`available_at $lte`); hybrid sparse+dense and a rerank API; Python SDK. Our corpus fits Starter; the backfill's ~500k upserts fit its monthly write units if spread over a few days or run once on Standard. External vendor: a new secret, egress, US region choice. |
| **Firestore vector search** | Vector index entries read are billed as document reads; at our volume within Firestore's daily free quota, effectively **$0**; no new vendor | Already the hosted operational store (0018). `find_nearest` with pre-filters through composite indexes; **2,048-dimension cap, 1,000 results cap**, KNN (exact) only, no hybrid or rerank; each vector lives on a document, so chunks become documents (fine at 500k). Locally there is no Firestore, so a second adapter is needed anyway. |
| **Vertex AI Vector Search** | Node-hours, no scale-to-zero: the smallest always-on node is on the order of **$65–100/month idle**; a moderate three-replica index is quoted at $700–800/month; plus index storage | Google-native, ANN at scale we do not have. Idle cost alone fails the first criterion. |
| **Vertex AI RAG Engine** (ADK `VertexAiRagRetrieval`) | Managed corpus and a managed vector DB; pricing bundles embedding, storage and retrieval and **was not verifiable to a per-month figure on this date** | The most ADK-native path: ingest documents, ADK retrieves. Chunking and metadata are the service's, so the `available_at` filter and our own chunk boundaries are harder to control; lock-in to a managed corpus format. Worth a bounded trial only if the ADK agent becomes the main surface. |
| **Vertex AI Search / Agent Search** (ADK `VertexAiSearchTool`) | Per-query pricing (order of dollars per thousand queries) plus data-store storage | Built for enterprise search over documents, not for point-in-time filtered retrieval; heaviest ease-of-use cost of the Google options. |
| **Cloud SQL or AlloyDB with pgvector** | Smallest Cloud SQL instance idles at roughly **$10–30/month**; AlloyDB more | A relational database we do not otherwise run; contradicts the repository rule against a second store unless it replaced Firestore, which 0018 rejected. |
| **Amazon OpenSearch Serverless** | Historically a floor of ~$175/month (dev) to ~$350/month; NextGen collections (GA May 2026) scale to zero | Off-stack (AWS), a second cloud identity and billing account. Excluded on Google integration and operational cost. |
| **Qdrant Cloud** | Free single node (0.5 vCPU, 1 GB RAM, 4 GB disk, ~1M 768-d vectors); **auto-suspends after a week idle, deleted after four** | Good engine, small free tier; the suspension rule is a trap for a research tool that may sit idle. Paid tiers start around the price of Pinecone Standard. |
| **Weaviate Cloud** | From **$45/month** (Flex) | No advantage over Pinecone at our scale and no free tier that fits. |
| **LanceDB on Cloud Storage** | Storage only (**~$0.02/GB-month**); compute is our own Cloud Run job or service | Embedded, serverless, open format; SQL-style filters; no vendor, no secret. Single-writer is fine (one daily job). Less polished than Pinecone; no managed rerank. Strong "no new vendor" alternative. |
| **sqlite-vec** | $0 | An extension inside the SQLite file we already own; exact and fast enough for one user's corpus; the right **local** adapter regardless of the hosted choice. |

## Scoring

Weights follow the owner's order: cost 35, efficiency 20, ease of use 20, ADK
integration 15, Google Cloud integration 10. Scores are 1–5 at *our* scale;
"efficiency" means query latency and operational effort for two users, not
throughput at millions of QPS.

| Option | Cost (35) | Efficiency (20) | Ease (20) | ADK (15) | Google (10) | **Weighted** |
|---|---|---|---|---|---|---|
| Pinecone Serverless | 4 | 5 | 5 | 4 | 2 | **4.15** |
| Firestore vector search | 5 | 4 | 3 | 4 | 5 | **4.25** |
| LanceDB on GCS | 5 | 4 | 3 | 4 | 4 | **4.15** |
| sqlite-vec (local only) | 5 | 4 | 4 | 4 | 1 | 3.95 |
| Vertex AI RAG Engine | 2 | 4 | 4 | 5 | 5 | 3.65 |
| Qdrant Cloud free | 4 | 4 | 4 | 4 | 2 | 3.70 |
| Vertex AI Vector Search | 1 | 5 | 3 | 4 | 5 | 3.05 |
| Cloud SQL pgvector | 3 | 4 | 3 | 4 | 4 | 3.45 |
| Weaviate Cloud | 2 | 4 | 4 | 4 | 2 | 3.10 |
| OpenSearch Serverless | 1 | 4 | 3 | 3 | 1 | 2.50 |

Weighted = Σ(score × weight) ÷ 100. Firestore edges Pinecone by a tenth of a
point, entirely on "no new vendor"; Pinecone wins ease of use and retrieval
features outright. At our scale the two are both about $0, so the decision is
not cost. It is whether the better retrieval ergonomics (hybrid search,
namespaces, rerank, a purpose-built SDK) are worth one more vendor and one more
secret.

## Recommendation (20 September 2026, superseded)

1. **Pinecone Serverless as the hosted retrieval adapter**, matching the
   owner's lean: start on Starter ($0); move to Standard ($50/month minimum)
   only when the corpus passes 2 GB or the backfill needs more than the monthly
   write units, and record that move as a decision. One index per embedding
   model (dimension is fixed per index), namespaces `smoke` and `poc`, metadata
   `cik`, `form`, `fiscal_year`, `item`, `accession`, `available_at` (epoch
   seconds, so `$lte` works), `embedder`. The API key is a secret entered with
   `sobres secrets set pinecone_api_key` (0018 OH15), never stored locally in
   cloud mode.
2. **sqlite-vec as the local adapter**, so `filings search` works on a laptop
   with no cloud and no key, and so the offline test suite has a real index.
3. **Firestore vector search kept as the documented no-new-vendor fallback**
   and **LanceDB on GCS as the open-format fallback**; neither is built until
   there is a reason (Pinecone pricing change, a data-residency need, or the
   owner reversing the lean). The `VectorIndex` port and its conformance suite
   are what make either a new file, not a project.
4. **ADK integration through one `FunctionTool`** wrapping `VectorIndex.query`
   with the `as_of` filter mandatory, exactly as the agent's other tools wrap
   registry commands (#69). Revisit Vertex AI RAG Engine only if the ADK agent
   becomes the primary surface and its managed chunking is acceptable.
5. **Change scores stay in numpy over SQLite** — no vector database is involved
   in the 0019 features themselves; that part of the design is unchanged.

## Consequences (of the superseded recommendation)

- New settings: `SOBRES_VECTOR_INDEX` (`sqlite` default, `pinecone`,
  later `firestore` | `lancedb`), `SOBRES_PINECONE_API_KEY` (secret),
  `SOBRES_PINECONE_INDEX` (name), region; doctor checks `provider:pinecone`
  (reachability, index exists, dimension matches the pinned embedder) and
  `extra:vectors` (sqlite-vec loadable).
- A `VectorIndex` protocol in `data/filings/vectors/base.py` (`upsert`,
  `query(vector, k, filters, as_of)`, `delete_by_accession`, `stats`), adapters
  under `data/filings/vectors/`, and one conformance suite that every adapter
  passes, including the point-in-time filter and the refusal to query an index
  built with a different embedder.
- A new 0019 command, `filings search "<query>" [--tickers …] [--as-of DATE]
  [--k 10]`, returning passages with accession, item, `available_at` and score;
  the same command is what the ADK tool and the website call.
- Costs at launch: $0 for Pinecone Starter, ~$0 for sqlite-vec; the trigger for
  Standard is written down above. Egress at $0.10/GB is negligible at our query
  volume.
- Risks: vendor pricing changes (mitigated by the port and the two fallbacks);
  index/embedder dimension drift (refused by the conformance rule); the
  Starter tier's five-index limit (one index per embedder is enough).

## Rejected

Vertex AI Vector Search (idle node cost), Amazon OpenSearch Serverless
(off-stack, cost floor), Weaviate (no fitting free tier), Cloud SQL pgvector (a
second database the repository rules forbid), Qdrant free tier (auto-suspension
on an idle research tool). Vertex AI RAG Engine and Vertex AI Search are
deferred rather than rejected: they are the ADK-native path if the agent
becomes the product.

## Sources checked on 20 September 2026

- Pinecone pricing and cost guide: https://docs.pinecone.io/guides/manage-cost/understanding-cost and vendor pricing summaries (Starter free tier limits; Standard $50 minimum; per-unit rates; egress since mid-2026)
- Firestore vector search and billing: https://docs.cloud.google.com/firestore/native/docs/vector-search and https://firebase.google.com/docs/firestore/pricing (index-entry reads billed as reads; 2,048 dimensions; 1,000 results)
- Vertex AI pricing: https://cloud.google.com/vertex-ai/pricing (Vector Search node-hours; storage)
- ADK tools: https://google.github.io/adk-docs/ (Agent Search tool, RAG retrieval tool, function tools)
- OpenSearch Serverless OCU pricing and the May 2026 NextGen scale-to-zero change; Qdrant Cloud free tier and suspension policy: https://qdrant.tech/pricing/ ; Weaviate Cloud pricing: https://weaviate.io/ ; LanceDB: https://www.lancedb.com/ ; sqlite-vec: https://alexgarcia.xyz/sqlite-vec/
