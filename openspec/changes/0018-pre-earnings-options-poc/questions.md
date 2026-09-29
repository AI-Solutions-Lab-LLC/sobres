# Decisions and open questions

JJ put fourteen trading questions to Sharon on 19–20 September 2026; her answers
are recorded here verbatim in substance and are the contract the rest of this
change now follows. A default that Sharon overrode is struck from `design.md`;
a question she left to the data becomes a **sweep parameter** the backtest must
report on, never a hardcoded choice. Where an answer conflicts with the math,
the data we can buy, or the compute budget, the conflict is written up in
[contradictions.md](contradictions.md) and the proposed resolution is marked
there, not silently applied.

## Decided by Sharon — 20 September 2026

| ID | Question | Sharon's answer | What changed |
|---|---|---|---|
| S1 | Structure and edge | **Long calls only.** "IV Ramp" = buy calls, sell before the print. "IV Crush" (sell calls, hold through) is the income strategy to graduate to later. Entry and exit days are *data dependent*: some ramps start three weeks out, typically two weeks; exit the day before. Paper only. | Baseline is `iv-ramp-long-call-v1`; the straddle is deferred, not the default. Entry day and exit day are sweep parameters (T-15…T-5 entry, T-1/T-2 exit). No orders. |
| S2 | Direction | Long calls only. Company criteria: high option volume; small trading cost (tight bid–ask on the call); history of IV ramp in the previous three quarters; mid-to-large-cap tech. | No trend gate in v1. Trend features are recorded and scored, not required. Ramp history uses the last **three** events, not four. Sector and market cap join the universe rule. |
| S3 | Capital and sizing | Never more than 5–10% on a single name. Start with any amount; trade size adjusts with the balance. Not automated: "we need to TALK about this". Max position size, stop losses and profit targets are decided *after* paper trading. | The 50k / 20% reserve / 20-25-25-20-10 cohort machinery is removed. The sleeve is an explicit input; per-name cap defaults to 5% and refuses above 10%. Portfolio simulation reports how many candidates a given sleeve can afford; it does not size real money. |
| S4 | Entry and exit timing | Data driven: stop-loss amount, profit target, entry time. | Stop, target and entry day are sweep parameters with a pre-registered grid; the report shows every cell. Exit T-1 close is primary (Sharon: "day before"), T-2 the conservative sensitivity — the reverse of the earlier default. |
| S5 | Contract | Expiry two weeks after the announcement (post-earnings drift holders keep that expiry liquid). Delta is the important choice: lean ATM, **50-delta** calls; 25-delta is for holding through earnings. | Expiry rule: the earliest standard expiry at least 14 calendar days after the release date; the guide's "first expiry after" is a sensitivity. Strike: nearest to 0.50 delta at the cutoff; ATM-by-spot fallback flagged when no delta is available. 25-delta is out of scope until the crush strategy has its own change. |
| S6 | IV gates and history | The right lookback is "how far back does this economic regime go": assume the second Trump term is the start window. | Study window starts **20 January 2025**. Ramp history counts only events inside the window. This makes the sample small; see contradictions C3 and C8. |
| S7 | "No expansion by T-3, scratch" | Company specific, tied to the stop-loss rule. | Modelled as one stop variant (`iv_no_expansion`) in the sweep, not a separate rule. Per-company thresholds are a later refinement once there is data to set them. |
| S8 | Liquidity and universe | Stock price does not matter. Market value is the starting point: mid-to-large-cap tech, **$5B minimum, $200B maximum** (higher if the list is short). Bid–ask **no more than 5 cents**; that usually implies enough OI and volume. | Universe = sector ∈ {tech, hedge sector} and $5B ≤ market cap ≤ $200B at the cutoff. Absolute spread ≤ $0.05 on the selected call is the liquidity gate; OI and volume are recorded and scored, not gated. The 200B ceiling and 5-cent spread interact badly; see C4. |
| S9 | Macro days | Agreed: skip if T-1 or the exit day is an FOMC decision, CPI, PCE or payrolls release; a calendar change after entry moves the exit earlier. | Unchanged. |
| S10 | Cohorts, cash, sectors | Tech plus **one more sector with a high negative beta relative to tech** as a hedge, chosen by the data, with the allocation between them also data driven. | Cohort/cash rules removed with S3. A `hedge-sector` report ranks sectors by rolling beta to tech and the choice is passed as `--diversifier-sector`, not computed silently. Long calls in a second sector are not a hedge in the usual sense; see C6. |
| S11 | Costs | $0.65 per contract per side is exactly right. | Unchanged; one leg per trade now, so two contract-sides per round trip. |
| S12 | What "it works" means | Work out a **scoring system** first; Sharon and JJ look at the scores and decide comfort; a pass/fail criterion comes after fine-tuning. | Promotion gates are replaced by a pre-registered score with a held-out calibration table. Nothing is labelled "validated" and no candidate is "actionable" until the score version has a held-out calibration table (EO9–EO11, Q16). |
| S13 | Data vendors | Sharon has no accounts or keys for Massive or ThetaData. "Let's talk about this." | Resolved 28 September 2026 as Q13 below: Massive Options Advanced plus Benzinga Earnings. See contradiction C2. |
| S14 | Guide's calendar and percentages | "No data. Just ignore this crap." | The 30–60%, 44% and 12–25% figures and the bank-date table are dropped from every requirement. The exchange calendar is the only calendar. |

## Resolved 28 September 2026

The owner decided the data vendor and turned the sizing and window questions
into CLI parameters with documented defaults
([design.md](design.md#62-parameters-and-defaults)). No trading question is
left open; the one remaining owner action is to subscribe to the two Massive
plans before A2 live acceptance and B6 (H3 in [tasks.md](tasks.md)).

| ID | Question | Resolution |
|---|---|---|
| Q13 | Which vendor supplies historical close bid/ask for options, and the earnings calendar? | Massive Options Advanced ($199/month, quotes and 5+ years, https://massive.com/pricing?product=options) plus the Massive Benzinga Earnings add-on ($99/month, https://massive.com/partners/benzinga). ThetaData is optional and deferred. |
| Q14 | Sleeve size and the per-name cap inside 5–10%. | `--sleeve` default 0.05 of `--account-equity` (default $100,000), refused above 0.25 without `--allow-large-sleeve`; `--per-name-cap` default 0.05 of the sleeve, refused above 0.10. |
| Q15 | Which sector is the diversifier? | `--diversifier-sector`, default none; run `options hedge-sector` first. |
| Q16 | Score threshold for "we would take this trade". | `--threshold` default 0.60 on the 0–1 score, labelled uncalibrated until the B6 calibration table exists; `options threshold set` persists another value per score version. |
| Q17 | May pre-regime history be used as a training set? | `--training current-regime` by default; `--training pre-regime` is opt-in and uses history back to March 2022; `--regime-start` defaults to 2025-01-20. |
| Q18 | Kelly sizing mode and fraction. | `--sizing fixed-cap` by default; `--sizing kelly` with `--kelly-fraction` default 0.25, reduce-only inside the cap. |

## Superseded questions

Q1–Q12 from the 18–19 September draft are answered by S1–S14 above, by Q13, or
retired with the cloud work (Q7 shared hosted workspace, Q11 cloud region and
recovery targets); their earlier text is in the git history of this file.
Q12's "Massive only" decision now stands for both the port design and
procurement.
