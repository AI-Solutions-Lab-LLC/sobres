# sobres quickstarts

Short, runnable walk-throughs for each part of sobres. Install and key setup are in the [README](../README.md#install-and-keys).

## Quickstart: the data layer

```bash
sobres data prices AAPL MSFT NVDA --start 2015-01-01          # Rich table on a TTY
sobres data prices AAPL --start 2020-01-01 --format csv > p.csv  # CSV when piped
sobres data factors --model ff5 --frequency monthly            # Fama-French + RF, decimal
sobres data fx EURUSD GBP/USD --start 2024-01-01               # ECB reference rates
sobres data macro DGS10 CPIAUCSL --start 2020-01-01            # needs a free FRED key
sobres cache info                                              # what is on disk, how old
sobres commands --format json                                  # the whole registry
```

Every data-emitting command takes `--format table|json|csv` (JSON is one
document at full precision; logs never touch stdout) and `--refresh` to bypass
the cache. A second identical call is served from the local SQLite file. Prices
default to the split- and dividend-adjusted close, state their currency, and
normalize pence- and cent-quoted listings to the major unit.

## Quickstart: optimization

```bash
sobres optimize markowitz --tickers AAPL MSFT JNJ XOM GLD --start 2015-01-01 --fill ffill
sobres optimize markowitz --tickers AAPL MSFT --start 2020-01-01 --fill ffill --objective min_variance --max-weight 0.6
sobres optimize frontier  --tickers AAPL MSFT --start 2020-01-01 --fill ffill --points 50 --format csv > frontier.csv
sobres optimize backtest  --tickers AAPL MSFT --start 2020-01-01 --fill ffill --rebalance quarterly --lookback 36m
sobres optimize risk      --tickers AAPL MSFT --weights 0.6 0.4 --start 2015-01-01 --fill ffill
```

`--fill` has no default on purpose: how provider gaps are handled changes every
number, so you say `drop`, `ffill` or `raise`. Ledoit-Wolf shrinkage is the
default covariance, transaction costs default to 10 bps per unit of cash-inclusive one-way turnover,
and USD portfolios use a dated FRED Treasury proxy when a key is configured.
Other currencies and missing keys use an explicit zero fallback; `--risk-free`
overrides it with an annual simple decimal rate. Every
in-sample result is labelled as such. A multi-currency universe needs `--base`;
returns are converted before any moment is estimated. Read
[why your backtest looks too good](why-your-backtest-looks-too-good.md)
before trusting the Sharpe ratio.

## Quickstart: factor analysis

```bash
sobres analyze stock NVDA --start 2015-01-01 --fill drop
sobres analyze factors NVDA --model ff5 --start 2015-01-01 --fill drop
sobres analyze factors --tickers AAPL MSFT NVDA --model ff5+mom --start 2015-01-01 --fill drop --format csv
sobres analyze factors NVDA --rolling 36 --start 2015-01-01 --fill drop
```

Excess returns (`r - RF`, with `RF` from the same Ken French file) regressed on
CAPM, Fama-French 3 or 5 factors, or 5 + momentum, monthly by default. Every
coefficient carries OLS and Newey-West standard errors, t-statistics and
p-values; alpha is annualized and, when its HAC p-value exceeds 0.05, the output
says it is not distinguishable from zero. `analyze stock` adds the price summary,
the 0002 risk panel, CAPM beta and current fundamentals with the note that they
are not point-in-time.

## Quickstart: goal planning

```bash
sobres plan retire --income 200000 --expenses 90000 --portfolio 400000 --return 0.07
sobres plan house --price 950000 --down-pct 0.20 --by 2029-06-01 --monthly 3000
sobres plan car --price 45000 --by 2027-01-01 --current 5000
sobres plan education --annual-cost 35000 --years 4 --starting 2038
sobres plan goal --target 250000 --by 2032-01-01 --monthly 1500 --simulate 10000
```

Real by default (today's dollars; the return you give is deflated by trailing
10-year CPI, or 2.5% without a FRED key) with `--nominal` as the alternative.
Every answer comes with a simulated success probability and the 10th to 90th
percentile outcomes; `--method bootstrap --history SPY` resamples real return
blocks so bad-early-years paths appear. The seed is printed. Taxes are not
modeled and the output says so.

## Quickstart: econometrics

```bash
sobres econ forecast ticker:AAPL --horizon 20             # ridge VAR on the equity-basic state
sobres econ forecast ticker:AAPL --model bvar --sector ticker:XLK
sobres econ evaluate ticker:AAPL --models var bvar --horizon 20
sobres econ volatility SPY --model garch --horizon 30
sobres econ diagnose DGS10
sobres econ regress --y AAPL --x SPY DGS10 --robust hac
```

`econ forecast` models a joint state, the stock's split-only log return, the
market return (`ticker:SPY` unless `--benchmark` says otherwise), log realized
volatility and the change in log dollar-volume activity, plus an optional
`--sector` series, with a ridge VAR (default) or a Minnesota-prior BVAR. Lag
order and shrinkage are chosen on three chronological validation blocks inside
the training window, never on the held-out dates. Every run reports a held-out
evaluation over the last 252 sessions against no-change and training-mean
controls (return and price errors, direction accuracy, out-of-sample R², 80%/95%
coverage), and the price table carries 80% and 95% bounds from a joint residual
bootstrap with parameter refits (VAR) or posterior-predictive draws (BVAR). The
point is the median price draw; the seed is printed. A negative or near-zero
skill is reported as such, a forecast is evidence, not advice. Univariate ARIMA
was removed with this revision; `--model arima` explains the replacement.
`econ evaluate` scores VAR and BVAR on identical dates and never picks a winner
for you. Elastic-net and boosted-tree forecasters and the FRED macro preset are
[deferred](../openspec/changes/0009-econometrics-forecasting/tasks.md).

## Quickstart: backtest a named strategy

Every strategy gets a name and a file before it is tested. The file holds a description and
up to ten parameters, each with the value tested first (`as_is`) and a search space. The
current options strategy, the daily scan-report trade, ships as
`strategies/bracket-call-v1.toml`.

```bash
sobres backtest strategy add strategies/bracket-call-v1.toml
sobres backtest run bracket-call-v1 --data-mode retrospective --sample-per-quarter 150
sobres backtest sample-size <run> --delta 0.02 0.05 0.10
pip install "sobres[backtest]"  # tested Optuna 5.x; sequential TPE, no pruning
sobres backtest run bracket-call-v1 --data-mode retrospective --replay-run <run> --optimizer optuna --trials 200
sobres backtest report <run>   # restores exact stored Markdown bytes, no providers
```

The default window is the last twelve closed quarters, with two held out. Sampling
allocates at least two candidates per nonempty quarter/sector/cap cell, then distributes
the remaining budget proportionally. It records inclusion probabilities and weights;
missing data and losing trades are never replaced. `--sample-per-quarter 0` requests a
census. `--max-events` is refused because taking the first events creates a biased sample.

Strict mode is the default and refuses the current providers' missing historical
constituent/cap/sector and earnings-vintage inputs before bulk loading. Explicit
`--data-mode retrospective` permits an exploratory run with those limitations visible.
Weights describe this available frame, not the entire historical market.

Runs preserve their inputs, metrics and report revisions in SQLite. Reports go to
`runs/backtest/YYYY-MM-DD--name--vN--runid/`: numbered Markdown reports, candidate sample,
trial attempts, trade shards of at most 500 rows, and read-only SQL queries. Report repair
uses committed SQLite content. `--replay-run` uses retained selection inputs with no
provider calls; old runs without snapshots cannot be replayed this way.

Means include weighted and unweighted results. Exploratory intervals resample whole
adjacent quarters and are unavailable below ten resolved quarters. Event-level P&L is
not portfolio performance: portfolio Sharpe/drawdown and RC/DSR/PBO stay unavailable
until a funded daily portfolio path is integrated. The baseline's midpoint fill is a
cost sensitivity; searches rank only ask/bid and dividend-excluding candidates by default.

`--monitor futility` checks feasibility after complete quarter batches. Quote-request
exhaustion or an impossible event target produces a partial, unranked report. The default
quote budget is 1,000, including warm-up/retries, **but metadata/Yahoo calls are not yet
covered by that budget**. The anytime-valid e-process has known-answer tests, but statistical
stopping is gated until validated quarterly portfolio returns are available; ordinary
bootstrap p-values never stop a run. Reports remain `research/inconclusive`.

After choosing a trial, `sobres backtest holdout <original-run> --trial <n>` reserves it
before fetching outcomes. Opening again requires `--reopen` and is marked contaminated;
overlapping observed quarters in other runs also count, across strategy names. Selection
replays cannot open another holdout. The default two-quarter holdout cannot establish
statistical significance under the ten-quarter inference guard.

## Quickstart: invest a saved portfolio (paper first)

```bash
sobres doctor --keys                                    # paper keys, typed without echo and verified
sobres portfolio save core --tickers AAPL MSFT --weights 0.6 0.4
sobres trade preview core --budget 1000                 # no side effects; prints a plan hash
sobres trade execute core --budget 1000 --plan <hash>   # records the intent, then submits
sobres trade status                                     # reconciles open/unresolved orders
sobres trade positions && sobres trade history          # what the broker reports; realized/unrealized
sobres trade close AAPL --quantity 4                    # preview, confirm, submit a sell
```

Single orders of any type, for stocks, ETFs and single-leg options by OCC symbol (0032).
`--type` defaults to `limit`; a market order needs `--type market`:

```bash
sobres trade order DXCM261120C00090000 --side buy --qty 1 --type limit --limit-price 3.40
sobres trade order AAPL --side buy --qty 10 --limit-price 100 \
  --order-class bracket --take-profit 110 --stop-loss 95       # entry plus both exits
sobres trade order AAPL --side sell --qty 5 --type trailing_stop --trail-percent 5 --time-in-force gtc
sobres trade open-orders                                       # the broker's open orders, any origin
sobres trade replace <order-id> --limit-price 3.60             # preview, confirm, replace
sobres trade cancel <order-id>
sobres trade close AAPL --type limit --limit-price 101
sobres trade preview core --budget 1000 --type limit --limit-offset-bps 10
```

The order rules the broker publishes (which types take which time in force, extended hours
only on a limit order, options in whole contracts, `day` or `gtc`, and no brackets) are
checked before any request, and a broken one exits 2 naming every problem.

The broker sits behind a Sobres-owned port (`data/brokers/base.py`); Alpaca is
the first adapter and the shared workflow, storage, accounting and commands do
not know its name. Sizing is whole shares from the saved weights, a budget,
current holdings, pending orders and fresh quotes, a 60/40 portfolio, a $1,000
budget and quotes of $100/$50 preview as 6 and 8 shares with $0 residual.
`execute` refuses a plan whose hash no longer matches (quotes moved, holdings
changed) and a plan already confirmed; a submission that times out is recorded
as `unresolved`, never as failed or filled, until `status` asks the broker.
P&L uses average cost (buy 10 @ 100, sell 4 @ 110, mark 6 @ 105 → 40 realized,
30 unrealized); deposits are cash flows, not profit. **Paper is the default.**
Live needs `alpaca_environment=live`, `trading_live_enabled=true`, `--live` and
a typed confirmation of the account id; `execute` and `close` only run from the
terminal. Credentials are secrets (0600 config, redacted, browser-locked).

## Quickstart: exchange rates and purchasing power

```bash
sobres fx rates EURUSD USDJPY --start 2015-01-01
sobres fx convert 100000 --from USD --to EUR --on 2026-09-01
sobres fx attribution --tickers NESN.SW 7203.T --base USD --start 2015-01-01 --fill drop
sobres fx hedge --tickers NESN.SW 7203.T --base USD --start 2015-01-01 --fill drop
sobres ppp compare --base USD --vs EUR GBP JPY
sobres plan retire --income 200000 --expenses 90000 --save-goal fire
sobres ppp adjust-goal --goal fire --to PRT
```

Attribution splits each asset's base-currency return into local, currency
and cross components that reconcile exactly, and reports currency risk with
the correlations that drive it. Hedged figures are a covered-interest-parity
approximation and say so. PPP is reported as a valuation gap with its
benchmark year and vintage, never as a forecast; `adjust-goal` restates a
goal at another country's price level beside the market-rate figure.

## Quickstart: saved state

```bash
sobres portfolio save core --tickers AAPL MSFT NVDA JNJ --weights 0.3 0.3 0.2 0.2
sobres optimize markowitz --portfolio core --start 2018-01-01 --fill ffill --save-run
sobres run list                          # newest first, with a one-line summary
sobres run show <id> --format json       # the complete stored record
sobres run diff <id-a> <id-b>            # two runs of the same command, side by side
sobres watchlist add tech NVDA AMD
sobres db info                           # path, schema version, size, rows per table
sobres db export --to ~/backups/sobres-$(date +%F).sqlite
```

One SQLite file holds the cache and everything you save; `sobres cache clear`
removes cached observations only and says what it preserved.

**No API key is required** for the core tool. Prices come from yfinance and factor
returns from the Ken French Data Library, both keyless. A free
[FRED key](https://fredaccount.stlouisfed.org/apikeys) unlocks macro series
and the live risk-free rate. `sobres init` asks for it and offers to verify it;
later, `sobres doctor --keys` does the same without echoing the key.

## Quickstart: the web UI

```bash
pip install "sobres[web]"
sobres open                        # starts the server if needed, opens the browser
sobres open doctor                 # straight to a view: settings, doctor, runs, run <id>, ...
sobres serve                       # http://127.0.0.1:8787, no browser
sobres serve --host 0.0.0.0        # prints a token once; required off loopback
```

Every command in the registry is an HTTP route (`POST /api/v1/<group>/<name>`,
documented at `/api/docs`) and a form in the single-page app. The form shows the
equivalent `sobres` command line as you fill it in. Long computations
(`markowitz`, `frontier`, `backtest`) run as jobs with real progress and a cancel
button; results carry the same provenance header, in-sample label and disclaimer
the CLI prints. A parity test fails the build if a command lacks a route or a
view, and the same inputs give byte-identical JSON on both surfaces.

The server binds loopback by default. Binding any other address requires a
deployment token, generated once and stored hashed; `sobres serve token rotate`
replaces it. Cookies are `HttpOnly`, `SameSite=Strict` and the token is never
accepted on a query string.
