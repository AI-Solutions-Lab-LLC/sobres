# Owner decisions (2026-10-07)

The answers to the open questions in [Export-To-Do-List.md](Export-To-Do-List.md). The
owner's numbered answers did not line up one-to-one with the TODO's seven questions. The
mapping below is the one this change assumes, and four answers were confirmed by follow-up
questions the same day.

| # | Topic | Owner's answer | What this change does |
|---|---|---|---|
| D1 | Strike selection (TODO Q1) | Columns for Largest ITM strike and Smallest OTM strike. If a strike equals the stock price, populate ATM. Add an "Exclude Reason" column. | Three column groups in the owner's order (ATM, Largest ITM, Smallest OTM), five fields each. ATM is filled only on an exact match. Exclude Reason is the last column. |
| D2 | Expiry | "Closest to over 10 business days after expiration". Follow-up: **10 or more** business days. | Expiry rule `after_10bd`: the earliest listed expiry with at least 10 NYSE sessions after the earnings date. An expiry exactly 10 sessions out qualifies. |
| D3 | Target IV (TODO Q2) | Reuse 0018. With insufficient history, leave the option data blank, Exclude Reason "Insufficient History". | 0018 `ramp_history` (three prior events in the study window). Fewer than three: every option field is blank. |
| D4 | Black-Scholes (TODO Q3) | American options. A dividend leaves the option data blank, Exclude Reason "Dividend". Day count Act/252. Follow-up: the dividend window is **run date through expiry**. | Black-Scholes is used only when no ex-dividend date falls in [run date, expiry]. The American call then equals the European one (Merton 1973). Time is sessions / `PERIODS_PER_YEAR["daily"]`. |
| D5 | Universe (TODO Q4) | Use 0018. A BO 10/21 company must not share a report with an AC 10/21 company. | 0018 universe: `--index` (0027), sector, cap band, US listing (0026). Membership by reaction session (D7). |
| D6 | Rate and calendar (TODO Q3 rate source, Q7 calendar) | Use 0018. | The 0018 NYSE `SessionCalendar`. The risk-free rate is 0015's proxy (FRED DTB3 with a key, Ken French RF without). |
| D7 | Window (TODO Q7) | See D5. Follow-up: **BO appears on the report run 11 business days before earnings. AC appears on the report run 10 business days before earnings.** | This replaces the TODO's "next 10 business days" window. Each company is on exactly one report: the one whose run date is 11 sessions before its reaction session. |
| D8 | Output (TODO Q5) | A single file per date with all the companies in the filter. | One CSV per run date, `<run-date>-options-scan-report.csv`, in `--out DIR`. |
| D9 | Command (TODO Q6) | "Options scan". Follow-up: a **new `options scan-report` command**. | A new registry command beside `options scan`. It reuses scan's universe, calendar and ramp code and does not change `options scan`. |
| D10 | Skill | Make this a Claude skill. | `.claude/skills/options-scan-report/SKILL.md`, with a registry invariant test. |

## Follow-up decisions (owner, 2026-10-08)

| # | Topic | Decision |
|---|---|---|
| D11 | Company name and Industry | Follow `Book1.csv`: not in the file. JSON keeps `company` and `industry`. |
| D12 | Call Price | The closing mid, `(bid + ask) / 2`. Bid and ask are in JSON. |
| D13 | Undeclared dividends | Agreed: an undeclared next ex-date is projected from the last four, and unreadable dividend data is its own exclusion (`Dividend Data Unavailable`). A name is never assumed to pay no dividend. |
| D14 | Ramp across strikes | Agreed: one historical ramp, from the near-the-money contract, added to all three strikes. |
| D15 | Report membership, restated | AC on Fri 2026-10-23 is on the 2026-10-09 report. BO on 2026-10-23 is on the 2026-10-08 report. This matches D7 and is pinned in SR2. |

## Target date (owner, 2026-10-08)

| # | Topic | Decision |
|---|---|---|
| D16 | Target date for AC releases | Confirmed: Target IV and Target Call Price for an AC release on D are projected to the close of D, the last close before the announcement. For BO on D it is D-1. Example: AC 2026-10-23 is projected to the 2026-10-23 close. Every row of a report shares one target date. |

## Taken in this change, not raised with the owner

- **Re-running a day** refuses to replace that day's file unless `--overwrite` is passed.
