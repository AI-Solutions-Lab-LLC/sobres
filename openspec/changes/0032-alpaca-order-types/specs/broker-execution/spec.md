# broker-execution. delta (0032)

## ADDED Requirements

### Requirement: One order of any supported type

`trade order <SYMBOL>` SHALL submit one order for a stock, an ETF or a single-leg option (OCC
symbol), with `--side`, `--qty` or `--notional`, `--type`, `--limit-price`, `--stop-price`,
`--trail-price`, `--trail-percent`, `--time-in-force`, `--extended-hours`, `--order-class`,
`--take-profit`, `--stop-loss`, `--stop-loss-limit` and `--client-order-id`. `--type` SHALL
default to `limit`; a market order SHALL require `--type market`.

#### Scenario: OT1 Limit option buy rests, then fills on replace
- **WHEN** `trade order DXCM261120C00090000 --side buy --qty 1 --type limit --limit-price 3.40 --yes` runs on the paper account with the contract marked 3.50
- **THEN** the order SHALL be recorded with status `new`, appear in `trade orders` and in `trade open-orders` with origin `sobres`
- **AND** `trade replace <id> --limit-price 3.60 --yes` SHALL record a new order that fills at 3.50 for 350.00 of cash, and the replaced order SHALL show `cancelled`

#### Scenario: OT2 Market only when named
- **WHEN** `trade order AAPL --side buy --qty 1 --yes` runs with no `--type` and no `--limit-price`
- **THEN** it SHALL exit 2 naming `--limit-price` and submit nothing
- **AND** the same with `--type market` SHALL fill 1 share at the 100.00 quote

#### Scenario: OT3 Stop and stop-limit orders trigger on the mark
- **WHEN** 10 AAPL are held at 100, a sell `stop` at 95 and a sell `stop_limit` with stop 95 and limit 94 rest, and the mark moves to 94.50
- **THEN** both SHALL fill at 94.50 once `trade status` asks the broker
- **AND** at a mark of 93 the stop-limit SHALL keep resting while a stop fills

#### Scenario: OT4 Trailing stop takes exactly one trail
- **WHEN** a `trailing_stop` order gives both `--trail-price` and `--trail-percent`, or neither
- **THEN** it SHALL exit 2 before any request
- **AND** with `--trail-percent 5` and `--time-in-force gtc` it SHALL be submitted and rest open

#### Scenario: OT5 Bracket buy with take-profit and stop-loss
- **WHEN** a bracket buy of 5 AAPL at limit 100 with `--take-profit 110 --stop-loss 95` is submitted, then the mark moves to 111
- **THEN** the entry SHALL fill at 100, its two exits SHALL start working, and the take-profit SHALL fill at 111 and cancel the stop-loss
- **AND** a bracket buy whose take-profit is not above its stop-loss SHALL exit 2

#### Scenario: OT6 OCO and OTO rules
- **WHEN** an `oco` order is not type limit or lacks a leg, or an `oto` order gives both legs or none
- **THEN** each SHALL exit 2 before any request
- **AND** an `oco` sell of held shares with both legs, and an `oto` buy with only `--stop-loss`, SHALL be submitted

#### Scenario: OT7 Notional and fractional stock orders
- **WHEN** `--notional 250 --type market` buys AAPL at 100
- **THEN** 2.5 shares SHALL fill and the recorded quantity SHALL be 2.5
- **AND** `--notional` with a limit order, or a fractional `--qty` with `--time-in-force gtc`, SHALL exit 2

#### Scenario: OT8 Extended hours take a limit order
- **WHEN** `--extended-hours` is given with a market order, with `--time-in-force ioc`, or on a bracket
- **THEN** each SHALL exit 2
- **AND** a limit order with `--extended-hours --time-in-force gtc` SHALL send `extended_hours: true`

#### Scenario: OT9 Option restrictions hold before any request
- **WHEN** an OCC symbol is ordered as `trailing_stop`, with `--notional`, `--extended-hours`, a bracket, a fractional `--qty`, or `--time-in-force ioc`
- **THEN** each SHALL exit 2 naming the option rule
- **AND** the broker SHALL receive no order request

#### Scenario: OT10 Time in force by order type
- **WHEN** a `stop` or `stop_limit` order asks for `ioc`, `fok`, `opg` or `cls`, or a bracket asks for `ioc`
- **THEN** it SHALL exit 2
- **AND** a limit order with `opg` SHALL be submitted with `time_in_force` `opg`

### Requirement: Rules are model validators

Cross-field order rules SHALL live in a pure core function called from the parameter model's
model validator, so an invalid combination fails validation with every problem listed, before
the handler runs. A capability the broker does not declare SHALL fail before any request.

#### Scenario: OT11 Cross-field rules fail validation
- **WHEN** `OrderParams` is built for a sell stop with no `--stop-price` and a `--trail-price`
- **THEN** pydantic validation SHALL fail listing both problems
- **AND** a broker declaring only market orders SHALL refuse a limit order before any request

### Requirement: Preview and confirmation before submit

Every `order`, `replace` and `cancel` SHALL print what it will do and ask for confirmation
unless `--yes` (paper); live SHALL need the setting, the enablement setting, `--live` and the
typed account id, as in 0016. They SHALL run only from the terminal.

#### Scenario: OT12 Declined confirmation submits nothing
- **WHEN** `trade order AAPL --side buy --qty 1 --limit-price 99` runs without `--yes` and the prompt is answered `n`
- **THEN** it SHALL exit 2, print the order description on stderr, and record and submit nothing
- **AND** `trade replace` and `trade cancel` answered `n` SHALL leave the order unchanged

#### Scenario: OT13 Live and HTTP are gated
- **WHEN** `trade order ... --live` runs without the live settings, or `order`, `replace` or `cancel` runs over HTTP
- **THEN** the first SHALL exit 3 naming the missing settings and the others SHALL refuse as terminal-only
- **AND** no order SHALL be recorded

### Requirement: Open orders, replace and cancel

`trade open-orders` SHALL list the broker's open orders without side effects, marking each
`sobres` or `external`. `trade replace <id>` and `trade cancel <id>` SHALL accept a Sobres order
id or a broker order id and record the broker's answer.

#### Scenario: OT14 Open orders include orders placed elsewhere
- **WHEN** a Sobres limit order and an order placed directly at the broker both rest
- **THEN** `trade open-orders` SHALL list both, origin `sobres` and `external`, with type and limit
- **AND** listing SHALL submit nothing

#### Scenario: OT15 Replace needs a change and an open order
- **WHEN** `trade replace <id>` gives no change, or names a filled order
- **THEN** the first SHALL exit 2 at validation and the second SHALL exit 2 saying only an open order is replaced
- **AND** neither SHALL record a new order

#### Scenario: OT16 Cancel an open order
- **WHEN** `trade cancel <id> --yes` names a resting Sobres order
- **THEN** the broker SHALL report `cancelled` and `trade orders` SHALL show it
- **AND** cancelling a filled order SHALL report `filled` as observed

### Requirement: Limit orders for rebalance and close

`trade preview`/`trade execute` SHALL accept `--type limit --limit-offset-bps N`, putting each
order's limit N basis points through its quote, rounded away from the market to the tick.
`trade close` SHALL accept `--type limit --limit-price P`. Market stays their default.

#### Scenario: OT17 Limit offset rounds away from the market
- **WHEN** the offset is 10 bps on a buy at 100.00, a sell at 50.00, a buy at 0.5 and a buy at 12.34
- **THEN** the limits SHALL be 100.10, 49.95, 0.5005 and 12.36
- **AND** an offset of 0 SHALL return the quote

#### Scenario: OT18 Rebalance with limit orders
- **WHEN** `trade preview core --budget 1000 --type limit --limit-offset-bps 10` runs on the 60/40 portfolio
- **THEN** rows SHALL carry limits 100.10 and 50.05, the plan hash SHALL differ from the market plan's, and `next_step` SHALL carry the flags
- **AND** `trade execute` with that plan SHALL submit limit orders, and `--limit-offset-bps` without `--type limit` SHALL exit 2

#### Scenario: OT19 Close with a limit price
- **WHEN** 6 AAPL are held and `trade close AAPL --type limit --limit-price 101 --yes` runs at a 100 mark
- **THEN** the sell SHALL rest with status `new` and be recorded
- **AND** `--type limit` without `--limit-price` SHALL exit 2

### Requirement: The adapter sends the documented body

The Alpaca adapter SHALL send `POST /v2/orders` with only the fields set, prices as decimal
strings and legs as `take_profit`/`stop_loss` objects, and `PATCH /v2/orders/{id}` for a replace.

#### Scenario: OT20 Request bodies
- **WHEN** a bracket stop-limit-leg order, a trailing stop and a notional order are submitted, and an order is replaced
- **THEN** the bodies SHALL match the documented shapes field for field
- **AND** a 422 from the broker SHALL be recorded as `rejected` with its message
