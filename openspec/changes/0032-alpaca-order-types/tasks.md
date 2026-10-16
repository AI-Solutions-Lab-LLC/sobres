# Tasks

One branch (`feat/205-alpaca-order-types`), one PR closing
https://github.com/AI-Solutions-Lab-LLC/sobres/issues/205. Work in wave order; each box names
the test that proves it.

## Wave 1: rules and port

- [x] **1. Order rules** in `core/orders.py` (types, classes, time in force, extended hours,
      notional, fractional, options, legs, replace) →
      `tests/core/test_orders.py::test_every_documented_valid_combination_passes`,
      `::test_every_documented_invalid_combination_is_named`, `::test_replace_needs_a_change`
- [x] **2. Limit offset and tick rounding** →
      `tests/core/test_orders.py::test_ot17_limit_offset_rounds_away_from_the_market`
- [x] **3. Broker port**: `OrderRequest` fields, `ReplaceRequest`, `open_orders`,
      `replace_order`, capabilities → `tests/data/broker_conformance.py::BrokerConformance::test_resting_limit_is_listed_replaced_and_cancelled`
      (fake and Alpaca fixture)

## Wave 2: adapters

- [x] **4. Alpaca body, open orders, PATCH** → `tests/data/test_alpaca_orders.py::test_ot20_request_bodies`,
      `::test_ot20_a_refused_order_is_recorded_as_rejected`
- [x] **5. Simulator order book**: resting orders, marks, legs, OCO, replace, option contracts
      (`tests/fixtures/synthetic/alpaca/contracts.json`) → `tests/cli/test_trade_orders.py::test_ot3_stop_and_stop_limit_trigger_on_the_mark`,
      `::test_ot5_bracket_buy_with_take_profit_and_stop_loss`
- [x] **6. Fake broker** rests limit/stop orders, lists and replaces → the conformance test in 3

## Wave 3: commands

- [x] **7. `trade order`** with validators and capability check → `tests/cli/test_trade_orders.py`
      `::test_ot1_…` to `::test_ot11_…`
- [x] **8. Preview, confirm and gates** → `::test_ot12_declined_confirmation_submits_nothing`,
      `::test_ot13_live_and_http_are_gated`
- [x] **9. `open-orders`, `replace`, `cancel`** → `::test_ot14_…`, `::test_ot15_…`, `::test_ot16_…`
- [x] **10. Limit rebalance and limit close** → `::test_ot18_rebalance_with_limit_orders`,
      `::test_ot19_close_with_a_limit_price`; 0016's `tests/cli/test_trade.py` unchanged and green
- [x] **11. Registry parity** for the four new commands → `tests/invariants/` (samples added)

## Wave 4: docs

- [x] **12. README and CHANGELOG (Unreleased)**
