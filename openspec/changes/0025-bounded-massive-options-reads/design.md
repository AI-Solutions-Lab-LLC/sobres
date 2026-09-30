# Design: bounded Massive options reads (0025)

## Quotes

`/v3/quotes/{options_ticker}?timestamp.lte=<16:00 NY>&order=desc&limit=1` returns the
newest quote at or before the close as its only row. The live endpoint adds a `next_url`
to older quotes whenever more exist, which is almost always. `pages()` followed it, and
for this read every later page is useless. The adapter now calls `_MassiveClient.get()`
once and takes `results[0]`. Budget accounting is unchanged: every attempt, retries
included, is one unit.

Rejected: `pages(max_pages=1)`. It would still raise the page guard when a `next_url` is
present.

## Contracts

The port gains four keyword-only, inclusive, optional bounds. `None` leaves a side open,
so existing callers and the network probe keep their meaning. Keyword arguments were
chosen over a `ContractWindow` dataclass: every source takes them directly, and the
fixture and fake sources share `base.within_bounds`.

The scan's window follows from `select_expiry`: `first_after` picks the earliest expiry
after the release, and `after_14d` picks the earliest at least 14 days after it. With a
monthly-only chain that expiry is at most about 35 days past the floor, so
`EXPIRY_LOOKAHEAD_DAYS = 45` past `release + EXPIRY_MIN_DAYS` always contains it. The
strike band is `STRIKE_BAND = 0.30` around the min and max close of the event's T-16..T-1
sessions. Those closes are already loaded when the contracts are read.

`options iv` needs, for every session in a month, the last expiry within 30 days and the
first beyond. Reading up to the month's last session + 90 days covers both on a chain
with monthlies only.

Rejected: filtering after a full read. That is the failure being fixed.
