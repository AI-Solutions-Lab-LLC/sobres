# Research — which parts of a filing are most indicative of price changes

Checked 20 September 2026 against the primary sources linked. These findings
motivate the feature list in `design.md`; none of them is a promise that the
features work on our universe or in our window, which is what the Wave D study
measures. Effect sizes are the papers' own, on their samples and periods.

## Ranked by evidence and by how directly Sobres can compute it

| Rank | Signal | Where in the filing | Finding | Source | Sobres feature |
|---|---|---|---|---|---|
| 1 | **Year-over-year text change** | Whole 10-K/10-Q, strongest in **Item 1A Risk Factors**, **Item 7 MD&A**, litigation and executive-team language | Firms that change their filings underperform non-changers for up to a year; changes predict lower earnings, more negative news and bankruptcies; **no reaction at the filing itself** (investors inattentive). Long non-changers / short changers earned up to 188 bp per month of alpha in 1995–2014. | Cohen, Malloy, Nguyen, *Lazy Prices*, J. Finance 2020 ([NBER w25084](https://www.nber.org/papers/w25084), [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1658471)) | `rf_change`, `mdna_change`, `doc_change` (cosine, Jaccard, embedding cosine); `rf_added/removed/modified` |
| 2 | **MD&A modification magnitude** | Item 7 | Price reaction to the 10-K scales with how much the MD&A was modified; analysts do not use it; usefulness declining over time | Brown & Tucker, J. Accounting Research 2011 ([Wiley](https://onlinelibrary.wiley.com/doi/10.1111/j.1475-679X.2010.00396.x)) | `mdna_change` |
| 3 | **Risk-disclosure increase → volatility and volume** | Item 1A sentence counts with risk words | Annual increases in risk sentences raise post-filing return volatility and trading volume; weaker for boilerplate that matches the industry | Kravet & Muslu, Rev. Accounting Studies 2013 ([Springer](https://link.springer.com/article/10.1007/s11142-013-9228-9)) | `rf_count_delta`, `rf_length_delta`, `rf_industry_distance` |
| 4 | **Risk-factor specificity** | Item 1A | Market reaction to the 10-K rises with specificity (named entities, numbers); analysts assess risk better | Hope, Hu, Lu, Rev. Accounting Studies 2016 ([Springer](https://link.springer.com/article/10.1007/s11142-016-9371-1)) | `rf_specificity` |
| 5 | **Risk type mix** | Item 1A classified as financial, tax, legal/regulatory, systematic, idiosyncratic, other | Mandatory risk-factor disclosures reflect the firm's actual exposures; investors react to the mix and word counts | Campbell, Chen, Dhaliwal, Lu, Steele, Rev. Accounting Studies 2014 ([abstract](https://www.researchgate.net/publication/228232319_The_Information_Content_of_Mandatory_Risk_Factor_Disclosures_in_Corporate_Filings)) | `rf_taxonomy_mix`, `rf_taxonomy_shift` (LLM labels) |
| 6 | **Finance-specific negative tone** | Whole document; MD&A | The Harvard negative list misclassifies three-quarters of 10-K "negatives"; a finance list relates to filing-period returns, volume, volatility, fraud and material weakness | Loughran & McDonald, J. Finance 2011 ([Wiley](https://onlinelibrary.wiley.com/doi/abs/10.1111/j.1540-6261.2010.01625.x)); word lists at [Notre Dame SRAF](https://sraf.nd.edu/loughranmcdonald-master-dictionary/) | `lm_negative`, `lm_uncertainty`, `lm_litigious`, their deltas |
| 7 | **Readability and length** | Whole document | Harder-to-read reports go with lower and less persistent earnings; file size is a robust readability proxy | Li 2008; Loughran & McDonald 2014 | `doc_size`, `fog` |
| 8 | **8-K items** | Form 8-K item codes | All items show abnormal volume and volatility at event and filing dates; some items drift after filing; unsigned measures are needed because content is mixed | Lerman & Livnat, Rev. Accounting Studies 2010 ([Springer](https://link.springer.com/article/10.1007/s11142-009-9114-7)) | `8k_count_30d/90d`, flags for 4.02 (non-reliance), 2.05/2.06 (exit costs, impairment), 5.02 (officer changes), 1.01/1.02 (material agreements), 3.01 (listing deficiency) |
| 9 | **Opportunistic insider trades** | Form 4 | Trades by insiders without a routine (same-calendar-month) pattern earn about 82 bp per month value-weighted; routine trades earn nothing | Cohen, Malloy, Pomorski, J. Finance 2012 ([SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1692517)) | `insider_opp_net_90d` |
| 10 | **SEC comment letters** | UPLOAD / CORRESP | Insiders sell ahead of revenue-recognition comment letters; remediation is costly; letters flag restatement risk | Dechow, Lawrence, Ryans, Accounting Review 2016 ([AAA](https://publications.aaahq.org/accounting-review/article/91/2/401/3743/SEC-Comment-Letters-and-Insider-Sales)); Cassell, Dreher, Myers 2013 | `comment_letter_open`, `comment_letter_topic` |
| 11 | **LLM reading of the numbers and text** | Financial statements; disclosures | GPT-4 given anonymized statements beats analysts at predicting the direction of earnings changes; LLM-based strategies show higher Sharpe than other models; errors concentrate in loss-making, volatile firms | Kim, Muhn, Nikolaev 2024 ([arXiv 2407.17866](https://arxiv.org/abs/2407.17866)) | Deferred: a challenger that scores the LLM's earnings-direction call on 0018's names, kept out of v1 |

## What this means for the design

1. **Change beats level.** Every text feature is computed as a difference from
   the same company's prior filing, not as a cross-sectional level. The
   cross-sectional level of negativity mostly measures the industry.
2. **Risk factors and MD&A first.** Items 1A and 7 carry most of the documented
   signal; Items 1, 1C, 7A and 9A are parsed because they are cheap once the
   item parser exists, and their features are labelled exploratory.
3. **The market ignores the filing day.** Lazy Prices finds no announcement
   effect, so the feature's value, if any, is in the months after the filing
   and it must be joined to 0018 as a slow-moving company attribute rather
   than an event trigger. The Wave D study therefore reports drift windows
   (+2…+60 and +2…+252 sessions), not just the filing-day reaction.
4. **Boilerplate is noise.** Kravet and Muslu's weaker results for
   industry-typical language argue for an industry-distance feature and for
   measuring per-factor changes rather than whole-document similarity alone.
5. **Insider and 8-K signals are faster.** They are the only features here that
   can change inside a pre-earnings window, so they are the ones the 0018 daily
   scan re-reads.
6. **The LLM is a labeller.** Its documented strength is reading and
   classifying; its documented weakness is confident error on volatile firms.
   It classifies risk factors into the Campbell taxonomy and summarizes what
   changed, with a schema, a pinned model and prompt, and a cached result per
   content hash. It does not rank stocks.

## EDGAR access facts used in the design

From the SEC's [developer resources](https://www.sec.gov/about/developer-resources),
[API page](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
and [full-text search FAQ](https://www.sec.gov/edgar/search/efts-faq.html):

- `https://data.sec.gov/submissions/CIK##########.json` — every filing's form,
  filing date, **acceptance date-time**, accession number, primary document,
  items (for 8-K); older filings in paged companion files.
- `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json`,
  `companyconcept`, and `frames/{taxonomy}/{concept}/{unit}/{period}` — XBRL facts.
- `https://efts.sec.gov/LATEST/search-index?q=…&forms=…&dateRange=custom&startdt=…&enddt=…`
  — full-text search since 2001; undocumented schema, no stability promise.
- `https://www.sec.gov/files/company_tickers.json` — ticker to CIK.
- `https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/` — filing index and
  primary documents.
- Financial Statement and Notes data sets — monthly bulk XBRL text and numbers.
- Fair access: no more than 10 requests per second across all machines; a
  `User-Agent` naming the application and a contact email; IPs that exceed the
  limit are blocked. Submissions update within about a second of acceptance,
  XBRL APIs within about a minute, longer at peak.
- Filings accepted after 17:30 ET receive the next business day's filing date;
  the adapter encodes the dissemination rule conservatively (available at the
  next 06:00 ET dissemination window when accepted after the cutoff) and a
  human task verifies it against the SEC's published schedule before Wave D.

Third-party wrappers (sec-api.io, EdgarTools and others) are convenient but are
not the official API; the port is designed against the SEC endpoints and any
wrapper would be an adapter behind it.
