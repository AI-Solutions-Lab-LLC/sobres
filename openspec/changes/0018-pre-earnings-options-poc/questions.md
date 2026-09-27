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
| S10 | Cohorts, cash, sectors | Tech plus **one more sector with a high negative beta relative to tech** as a hedge, chosen by the data, with the allocation between them also data driven. | Cohort/cash rules removed with S3. A `hedge-sector` report ranks sectors by rolling beta to tech and the choice is recorded as a decision, not computed silently. Long calls in a second sector are not a hedge in the usual sense; see C6. |
| S11 | Costs | $0.65 per contract per side is exactly right. | Unchanged; one leg per trade now, so two contract-sides per round trip. |
| S12 | What "it works" means | Work out a **scoring system** first; Sharon and JJ look at the scores and decide comfort; a pass/fail criterion comes after fine-tuning. | Promotion gates are replaced by a pre-registered score with a held-out calibration table. Nothing is labelled "validated" and no candidate is "actionable" until a threshold is frozen by both owners (new scenarios EO9–EO11). |
| S13 | Data vendors | Sharon has no accounts or keys for Massive or ThetaData. "Let's talk about this." | Still open: see Q13 below and contradiction C2. Offline work does not wait on it. |
| S14 | Guide's calendar and percentages | "No data. Just ignore this crap." | The 30–60%, 44% and 12–25% figures and the bank-date table are dropped from every requirement. The exchange calendar is the only calendar. |

## Decided by JJ — 26 September 2026

| ID | Question | JJ's answer | What changed |
|---|---|---|---|
| J1 | Sign-in for the hosted site (ADR 0001) | **Accept the ADR**: Firebase Authentication with Identity Platform — Google sign-in and passwordless email links, Google sends the mail — on top of the Firestore storage that already ships. | D3's identity boundary: `auth_backend=firebase`, an allowlist of verified email addresses with owner/viewer roles, the server's own signed HttpOnly session cookie with a CSRF token, no deployment-token path in the hosted profile; new scenarios OH18–OH20. Enabling the providers and authorizing the service host are console steps recorded under H0. |

## Still open

| ID | Question | Proposed default until answered | Needed before |
|---|---|---|---|
| Q13 | Which vendor supplies historical close bid/ask for options, and who pays? Massive's key authenticates but quotes and earnings return 403; ThetaData has no account; Sharon has neither. JJ's message says the keys "are there" — the audit in [credentials-and-integration.md](credentials-and-integration.md) says otherwise for the datasets we need. | Design the port from both vendors' documentation; buy nothing until the data-shape question in C2 is settled in a call. Offline fixtures and math proceed now. | A2 live acceptance, B6 |
| Q14 | Sleeve size for the paper account, and the per-name cap inside 5–10%. | 5% per name, sleeve supplied on the command line and printed in every result. | Paper tracking (C2 wave) |
| Q15 | Which sector is the hedge sector, once the beta report exists? | None selected; universe is tech only until a sector is recorded. | Universe freeze for B6 |
| Q16 | Score threshold for "we would take this trade", and the paper-trading period before it is frozen. | No threshold; every candidate is labelled research. | Recommendation publication (C3) |
| Q17 | Whether pre-regime history (March 2022 → January 2025 for Massive quotes) may be used as a training set with the regime as the held-out set, as proposed in C3. | Use it, labelled, for exploration; report regime-only figures beside it. | B4 |
| Q18 | Should the portfolio layer offer the optional Kelly sizing mode described in section 4.2a, and at which fraction? It sizes paper only and can only reduce below the per-name cap. | Off by default; quarter Kelly when enabled; abstain when the estimate is unavailable. | Portfolio layer (B3) |
| Q7 | One shared workspace for JJ and Sharon at the default `run.app` URL? | Two allowlisted identities, one workspace, default URL, no public signup. | Hosted identity |
| Q11 | GCP region, billing-alert recipients, recovery targets. | `us-central1`; daily logical backup; 24h recovery point, 4h recovery time. | Cloud deployment |

## Superseded questions

Q1–Q6, Q8–Q10 and Q12 from the 18–19 September draft are answered by S1–S14
above or by the credentials audit; their earlier text is in the git history of
this file. Q12's "Massive only" decision stands for the *port design* but not for
procurement, which S13 reopened.
