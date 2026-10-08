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

## Decisions taken in this change, open to the owner's veto

- **Columns dropped from the TODO.** The TODO listed Company name and Industry. `Book1.csv`
  does not, and the CSV is treated as the newer layout. JSON keeps `company` and `industry`,
  because they cost nothing there.
- **Target date for AC releases.** The target is the last close before the announcement:
  D-1 for BO on D, and D for AC on D. It is the same session for every row of a report.
- **Call Price is the closing mid.** This matches `options scan`'s `call_mid`. Bid and ask are
  in JSON.
- **Undeclared dividends are projected**, and dividend data that cannot be read is its own
  exclusion (`Dividend Data Unavailable`). A name is never assumed to pay no dividend.
- **Re-running a day** refuses to replace that day's file unless `--overwrite` is passed.
