# backtesting-harness. delta (0032)

## ADDED Requirements

### Requirement: The event screen in the replay, point in time

`backtest run max-itm-call-v1 --event-screen` SHALL screen each replayed event with only the
8-K filings whose `available_at` is before that event's entry close, and SHALL report the
flagged trades' outcomes beside the unscreened result, labelled in-sample. It SHALL NOT drop
flagged trades from the headline result.

#### Scenario: EV4 No look-ahead in the replayed screen
- **WHEN** a replayed event enters at the 2025-04-10 close and its company filed a deal 8-K disseminated at 2025-04-10 17:30 ET
- **THEN** that event SHALL not be flagged, and an 8-K disseminated at 2025-04-09 17:30 ET SHALL flag it
- **AND** the report SHALL show the flagged and unflagged trades' counts, mean return and p5 to p95 beside the headline, under an `in-sample` label, with the headline unchanged
