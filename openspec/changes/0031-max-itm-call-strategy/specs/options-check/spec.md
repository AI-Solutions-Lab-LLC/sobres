# options-check. delta (0031)

## ADDED Requirements

### Requirement: Checks at 12:00 and 15:00 ET

`options check` SHALL be a registry command (`options.check`) taking `--at` with the values
`12:00` and `15:00` only, `--as-of` and `--format table|json|csv`. It SHALL decide exits only:
entries are the scan report's, at its close (D13). It SHALL read current quotes through the
options port and SHALL never record a position, record a closure or send an order. Run on a
non-session it SHALL exit 0 and say so.

#### Scenario: MX10 Two check times only
- **WHEN** `options check --at 13:00` runs, or `options check --at 15:00` runs on Saturday 2026-10-17
- **THEN** the first SHALL exit 2 naming `12:00` and `15:00`, and the second SHALL exit 0 stating that 2026-10-17 is not a session
- **AND** the CLI/API parity suite SHALL find a route and a form for `options.check`

### Requirement: Quote age and the stale label

Each row SHALL carry `quoted_at` and `age_min`, the quote's age at the check time in minutes
(the provider reports no feed delay of its own). A quote more than 15 minutes old at the check,
or none at all, SHALL be labelled `stale` and log one WARNING.

#### Scenario: MX11 Quote age and the stale label
- **WHEN** at the 12:00 check on 2026-10-08 an open position's quote is stamped 11:40, and another's 11:58
- **THEN** the first SHALL show `age_min` 20 and be labelled `stale`, and the second SHALL show 2 and not be
- **AND** stdout SHALL be identical at every log level

### Requirement: Exit decisions for open positions

At either time, the check SHALL decide every open paper position recorded under
`max-itm-call` from the target and entry price saved when it was recorded, as `hold`,
`take_profit`, `stop_loss` or `time_exit`. `options position record` SHALL save the target
price and the strategy with the position; a position recorded before 0031, with
`--strategy none`, or with no target above its entry SHALL be listed as `not_managed` and
never decided.

#### Scenario: MX16 Saved levels drive the decision
- **WHEN** a position recorded at 4.00 with saved target 6.00 shows a mid of 5.60 at the 15:00 check, and a pre-0031 position is open
- **THEN** the first SHALL be `take_profit`, and the second SHALL be `not_managed`
- **AND** the store SHALL be unchanged after the check
