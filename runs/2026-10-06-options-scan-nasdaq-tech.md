# sobres options scan: Nasdaq-100 tech, 2026-10-06

Rerun of [2026-10-05](2026-10-05-options-scan-nasdaq-tech.md) with the same defaults. Research
only, paper sleeve, score uncalibrated.

## Bottom line

**The scan has no usable rows.** It started at 08:57 PT, before the close. With no `--as-of`
the cutoff is today, today had no closing quotes yet, and every event inside the entry window
came back `no_cutoff_data`. Issue [#185](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/185).
Run the scan after the close (after about 2pm PT), or pass `--as-of` with the last closed
session.

The universe and the calendar are still good, and five names are now inside T-15..T-5, up from
two yesterday.

## Run

| | |
|---|---|
| sobres | 2.4.0 (`pip install --upgrade sobres`, latest on PyPI) |
| Python | 3.11.9 |
| Commands | `sobres options universe`, `sobres -v options scan`, `sobres options calendar --from 2026-10-07 --to 2026-11-15 --tickers ...` |
| Parameters | all defaults: `--index nasdaq100`, Information Technology, `--market us`, cap $5B to $200B, 28-day window, $5,000 sleeve, threshold 0.60 |
| Scan window | releases 2026-10-07 to 2026-11-03 |
| Wall time | 74 min (15:57 to 17:11 UTC), Mac kept awake with `caffeinate` |
| Provider requests | 11,647 Massive, 0 retries |

## Universe

62 Nasdaq-100 names report inside 28 days (54 yesterday). 40 are out on sector and 12 on the
$200B ceiling: AAPL, AMD, ASML, INTC, KLAC, LRCX, MSFT, PLTR, SHOP, SNDK, STX, TXN (AMD and
SHOP are new since yesterday).

**Admitted (10):** ADP $103B, **ALAB $68B (new)**, CDNS $97B, FTNT $135B, MPWR $73B, MSTR $66B,
NXPI $61B, ROP $36B, TER $69B, WDC $159B.

## Calendar

| Ticker | Release | Session | Status | Change since 10/05 |
|---|---|---|---|---|
| ROP | Thu 10/22 | BMO | confirmed | |
| CDNS | Mon 10/26 | AMC | confirmed | now confirmed |
| NXPI | Tue 10/27 | AMC | confirmed | |
| TER | Tue 10/27 | AMC | estimated | |
| ADP | Wed 10/28 | BMO | confirmed | entered the window (T-15) |
| FTNT | Wed 10/28 | AMC | confirmed | entered the window (T-15) |
| MPWR | Thu 10/29 | AMC | estimated | |
| MSTR | Thu 10/29 | AMC | estimated | |
| WDC | Thu 10/29 | AMC | estimated | |
| ALAB | Tue 11/03 | AMC | estimated | new name |

## Scan rows

| Ticker | Release | Entry | Status | Reason |
|---|---|---|---|---|
| ROP | 10/22 | T-11 | ineligible | insufficient_history, no_cutoff_data |
| CDNS | 10/26 | T-13 | ineligible | insufficient_history, no_cutoff_data |
| NXPI | 10/27 | T-14 | ineligible | insufficient_history, no_cutoff_data |
| TER | 10/27 | | ineligible | unconfirmed_at_cutoff |
| ADP | 10/28 | T-15 | ineligible | insufficient_history, no_cutoff_data |
| FTNT | 10/28 | T-15 | ineligible | insufficient_history, no_cutoff_data |

- `no_cutoff_data`: no closing quote for the cutoff session, because it had not closed yet. This is #185, not a property of the names.
- `insufficient_history`: too few prior events with usable quotes since 2025-01-20. Same as yesterday for ROP and NXPI, and now also CDNS, ADP and FTNT.
- MPWR and MSTR (10/29) are one session outside T-15. ALAB (11/03) is further out.
- WDC was skipped again as `provider_error`. 2.4.0 does not say why; the error text arrives with the fix for [#180](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/180) in the next release.

## Problems

| Issue | What | Status |
|---|---|---|
| [#185](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/185) | Scan run before the close marks every in-window event `no_cutoff_data` | new, open |
| [#179](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/179) | No quote cache: 11,647 requests today vs 9,984 yesterday for nearly the same history | open |
| [#180](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/180) | WDC skipped with no error text | fixed on main, not released |
| [#184](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/184) | This `runs/` folder | this PR |

## Next

1. Rerun after today's close (after about 2pm PT): `caffeinate -i sobres options scan`. ADP, FTNT, CDNS, NXPI and ROP are all in the window, so that run decides whether any of them clears the spread and history gates.
2. Release 2.4.1 with the fixes for #177, #180 and #182 so WDC's skip reason shows up.
3. Do #179 before running this daily. Two runs have now cost about 21,600 requests.
