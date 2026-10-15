# options-data. delta (0031)

## ADDED Requirements

### Requirement: Intraday quotes at a time of day

The options port SHALL offer `quote_at(contract_ids, at, budget)`, returning per contract the
NBBO at or before `at`, else the last trade at or before `at`, tagged with `source`
(`nbbo` or `last_trade`) and `quoted_at`; with neither it SHALL return no quote, never a zero.
An `intraday` capability flag SHALL say whether a source can answer. Every source SHALL pass the
shared conformance suite, and `sobres doctor` SHALL show whether the Massive key is entitled to it.

#### Scenario: MX17 NBBO, then last trade, then nothing
- **WHEN** a fixture contract has NBBO quotes at 11:52 and 12:03 and a trade at 11:58, a second has only a trade at 11:20, and a third has neither, and `quote_at` is asked for 12:00
- **THEN** the first SHALL return the 11:52 NBBO with source `nbbo`, the second the 11:20 trade with source `last_trade`, and the third no quote
- **AND** a source without the `intraday` capability SHALL say so before any request
