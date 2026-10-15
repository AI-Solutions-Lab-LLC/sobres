# Installation

Three ways to run sobres, from the terminal outward. The CLI is the primary
surface and the source of every other one: the web UI and the API are
generated from the same command registry, so anything the web UI can show, the
CLI can compute, and the other way round. Everything runs on a machine you
control.

| Path | For | Status |
|---|---|---|
| [1. The CLI](#1-the-cli) | Daily use on your own machine | Shipped (1.1.0; keys and uninstall in 1.3.0) |
| [2. The local web UI](#2-the-local-web-ui) | The same commands in a browser on your machine | Shipped (1.1.0) |
| [3. Docker](#3-docker) | Running it on a server you control | Shipped (1.1.0); see [DEPLOYING.md](DEPLOYING.md) |
| [4. Pre-earnings options research](#4-pre-earnings-options-research) | The `sobres options` commands and their data plans | Shipped (0018), except the real-history run, which needs the data subscriptions |

Nothing here is investment advice. Every report the tool prints says so.

## 1. The CLI

Python 3.11 or newer.

### Install and set up

```bash
pip install sobres
sobres --version
sobres init                   # asks for the API keys below, typed without echo
sobres doctor                 # every check is actionable; offers any key still missing
```

`pip install sobres` works with **no API key**: prices, factor data, exchange
rates and PPP are keyless. Every key below is optional and every prompt can be
skipped with Enter. Each one unlocks something, and `sobres init` says what
before it asks.

| Key | Setting | Unlocks | Get it (free to start) |
|---|---|---|---|
| FRED | `SOBRES_FRED_API_KEY` | 800,000+ Federal Reserve series and the live risk-free rate behind every Sharpe ratio | https://fredaccount.stlouisfed.org/apikeys |
| Alpaca pair | `SOBRES_ALPACA_KEY_ID`, `SOBRES_ALPACA_SECRET_KEY` | `sobres trade`: preview, place and track orders, on a paper account with simulated money by default | Sign up at https://app.alpaca.markets/signup, then https://app.alpaca.markets/paper/dashboard/overview → API Keys → Generate |
| Massive (formerly Polygon.io) | `SOBRES_MASSIVE_API_KEY` | US stocks and options data and the earnings calendar for `sobres options` ([section 4](#4-pre-earnings-options-research)); the key is stored and verified by `init` | Sign up at https://massive.com/dashboard/signup, then https://massive.com/dashboard/keys |
| SEC contact address (planned, 0019) | `SOBRES_SEC_CONTACT_EMAIL` | `sobres filings`; EDGAR requires it in the User-Agent, it is not a secret | Your own email |
| Anthropic (planned, 0019) | `SOBRES_ANTHROPIC_API_KEY` | The LLM labelling step of `sobres filings` | https://console.anthropic.com |

What happens to a key you type:

- The prompt hides it. It never appears on screen, in shell history or in any output.
- `init` offers one request to verify each key (FRED, Massive) and the Alpaca
  pair together against `/v2/account` for the environment you chose.
- It is stored in the config file at mode `0600` (`sobres config path` prints
  where), never in the database, and redacted everywhere.

Add or change keys later without rerunning setup:

```bash
sobres doctor                 # in a terminal: "2 API keys are not set ... Enter them now?"
sobres doctor --keys          # ask for every key again, including ones already set
sobres config set massive_api_key <KEY>   # scripted route; the value lands in shell history
```

Doctor never prompts when its output is `--format json` or `csv`, when stdin is
not a terminal, or with `--no-prompt-keys`.

### Extras

| Extra | Adds | Install |
|---|---|---|
| `econ` | VAR/BVAR forecasts, GARCH, robust regression | `pip install "sobres[econ]"` |
| `web` | `sobres serve` and `sobres open` | `pip install "sobres[web]"` |
| `opt` | CVaR and robust objectives (cvxpy) | `pip install "sobres[opt]"` |
| `data` | Extra macro readers through pandas-datareader | `pip install "sobres[data]"` |
| `otel` | OpenTelemetry tracing, inert until `OTEL_*` is set | `pip install "sobres[otel]"` |
| `all` | Everything above | `pip install "sobres[all]"` |

pip installs an extra only when you name it, so a plain `pip install sobres`
has none; `sobres doctor` lists which are installed.

### Upgrade

```bash
sobres upgrade                # detects pip, pipx, uv or the container and runs the matching command
# or directly: pip install --upgrade sobres
```

Your config file, keys and database live outside the package, so an upgrade
keeps them. Database migrations are forward-only and apply on the next command,
with a backup written first. If the new version asks for a key you have not set,
`sobres doctor` offers it.

### Uninstall

`pip uninstall sobres` removes the package and nothing else: pip runs no package
code on uninstall, so the config file with your API keys and the SQLite database
stay in your user directories. To remove everything, run this instead:

```bash
sobres uninstall --dry-run    # list exactly what would go; changes nothing
sobres uninstall              # asks, removes it, then runs pip/pipx/uv uninstall for you
```

It removes the config file (API keys), the SQLite database with its `-wal`,
`-shm` and migration backups, the log file if you set one, and the default
sobres directories once they are empty. Options: `--keep-data` keeps the
database, `--files-only` leaves the package installed, `--yes` skips the
question (required when there is no terminal). It never deletes a directory
holding files it did not create and never touches a PostgreSQL database.

Already ran `pip uninstall sobres`? The files are here:

| OS | Config file and database |
|---|---|
| macOS | `~/Library/Application Support/sobres/` |
| Linux | `~/.config/sobres/config.toml` and `~/.local/share/sobres/sobres.db` |
| Windows | `%LOCALAPPDATA%\sobres\sobres\` |

## 2. The local web UI

```bash
pip install "sobres[web]"
sobres serve                  # http://127.0.0.1:8787, loopback only
sobres open doctor            # starts the server if needed and opens a view
```

The UI's forms and views are generated from the command registry; there is no
analysis on the web that is not a CLI command. Binding a non-loopback address
requires a deployment token, printed once and stored hashed; `sobres serve token
rotate` replaces it.

## 3. Docker

```bash
docker run -p 8787:8787 -v sobres:/data aisolutionslab/sobres serve --host 0.0.0.0
sobres deploy compose > docker-compose.yml     # generated from your resolved config
sobres deploy check                            # doctor's checks plus image, mount, bind, token
```

Full details, the volume layout and backups: [DEPLOYING.md](DEPLOYING.md).

## 4. Pre-earnings options research

`sobres options` is a research workflow, not a trading service: a point-in-time
backtest of buying calls into the implied-volatility ramp before earnings, a
pre-registered sweep, a versioned candidate score, and paper recommendations.
It never places an order and every result is labelled research. It runs on your
machine, from the CLI, and needs no cloud account.

### Data plans and settings

The commands read options and earnings data from Massive. As of 28 September
2026 the minimum plans are Options Advanced (quotes and 5+ years of history,
https://massive.com/pricing?product=options) and the Benzinga Earnings add-on
(https://massive.com/partners/benzinga). Massive sets the prices. Without them
the commands run against recorded fixtures in tests only; a live run reports the
missing entitlement and stops.

| Setting | Default | Purpose |
|---|---|---|
| `SOBRES_MASSIVE_API_KEY` | none | The Massive key (secret; entered by `sobres init`) |
| `SOBRES_OPTIONS_PROVIDER` | `massive` | Options data adapter |
| `SOBRES_EARNINGS_PROVIDER` | `massive-benzinga` | Earnings calendar adapter |
| `SOBRES_OPTIONS_STUDY_START` | unset (earliest entitled date) | First session of the backfill and backtest window |
| `SOBRES_OPTIONS_REQUEST_BUDGET` | unset (unbounded) | Most provider requests one run may spend; the run stops at a checkpoint and reports what it covered |
| `SOBRES_PROVIDER_RETRY_ATTEMPTS` | `5` | Tries per provider request before giving up on a rate limit (429), a timeout, or an outage (5xx). Waits are 1, 2, 4, 8 seconds with jitter, longer if the server sends `Retry-After` |
| `SOBRES_YFINANCE_MIN_INTERVAL_MS` | `500` | Minimum gap between Yahoo Finance calls. Raise it if `options universe` reports names as `rate_limited` |

`sobres doctor` checks each one and prints the fix for any that is wrong. Its `retry-policy` line
shows the backoff schedule a throttled run will follow.

### The workflow

```bash
sobres options universe                      # names the strategy may trade (Nasdaq-100, US listings; --index sp500|all and --market any to widen)
sobres options calendar                      # earnings events with every retained revision
sobres options sweep --end 2026-06-30        # the pre-registered grid, every cell reported
sobres options evaluate 1 --reason "rule"    # record whether a saved version passes your stated rule
sobres options scan                          # candidates for the next session, with score components
sobres options publish                       # scan, then keep each candidate as a recommendation revision
sobres options recommendations --history     # what was recommended, every revision
sobres options promote 1 --reason "rule met" # terminal only; pins evidence; --rollback undoes it
sobres options position record ...           # mark a paper position you entered by hand
```

`sobres options --help` lists the rest (`iv`, `ramp`, `hedge-sector`, `backtest`,
`score`, `models`, `threshold`). Every parameter's help text states its default and
why: the paper sleeve is 5% of account equity (refused above 25% without
`--allow-large-sleeve`), the per-name cap is 5% (refused above 10%), and the score
threshold 0.60 is labelled uncalibrated until a held-out calibration table exists.

Artifacts (Parquet and JSON) live under your user data directory and the pointers
in the SQLite database. `sobres cache clear` never removes them. The optional
local UI (`sobres serve`) shows candidates with score components, models,
recommendation history and paper positions; promote and threshold changes stay
in the terminal.

### The daily report (`options scan-report`)

`sobres options scan-report` writes one Excel workbook per trading day
([0028](../openspec/changes/0028-daily-earnings-report/),
[0029](../openspec/changes/0029-excel-template-exports/),
[0031](../openspec/changes/0031-max-itm-call-strategy/)). It lists every universe company whose
first trading session after its earnings release is 11 sessions after the run date: a company
reporting before the open on day D is on the report run 11 sessions before D, and one reporting
after the close on D is on the report run 10 sessions before D. Each company is on exactly one
report. The report is that day's buy list (0031): its candidates are bought at the run date's
close, at the closing mid it priced.

The default universe is every common stock with a primary NYSE or NASDAQ listing, from a dated
snapshot of the Nasdaq Trader symbol directory that ships with sobres (`--index nyse-nasdaq`),
with no market-cap band. `--index nasdaq100` or `sp500`, and `--cap-min` / `--cap-max`, narrow
it. `sobres doctor` warns when the snapshot is older than 90 days; refresh it with
`python scripts/refresh_index_constituents.py --only nyse-nasdaq` from a checkout.

```bash
sobres options scan-report --out ~/sobres-reports              # the last closed session's report
sobres options scan-report --as-of 2026-10-07 --out ~/sobres-reports
sobres options scan-report --out ~/sobres-reports --overwrite  # replace that day's file
sobres options scan-report --index all --all-sectors --no-cap-ceiling --cap-min 1 --out ~/sobres-reports  # every US-listed name on the calendar
```

The file is `<DIR>/<run date> - Options Scanner.xlsx`, filled from the owner's Options Scanner
template that ships with sobres: the template's column widths, colors, shading, borders,
merged group labels, number formats, hidden gridlines and 75% zoom are kept, and IVs display
as percentages. Row 1 holds the group labels (`ATM`, `Largest ITM`, `Smallest OTM`), row 2 the
column names, then from row 3 one row per company, ranked by projected return (Target Call
Price / Call Price - 1 of its best call, highest first; rows without one last, by earnings date
and ticker). Cells hold numbers and dates, unrounded; the cell formats round for display, and
Market Cap is in dollars, shown in millions. A blank field is an empty cell:

| Columns | Meaning |
|---|---|
| Ticker, Market Cap, Last Closing Price | the name, its cap in USD, the run date's close |
| Earnings Date, Before Open/ After Close | the release date and `BO` or `AC` |
| Call Description, Call Price, Call IV | per group: the call (`AAPL 2026-11-06 105 C`), its closing mid, the Black-Scholes IV of that mid |
| Target IV, Target Call Price | per group: IV plus the median IV ramp of the name's last three earnings, and Black-Scholes at that IV valued at the last close before the release |
| Exclude Reason | why a row or group is blank (`Insufficient History`, `Dividend`, `Dividend Data Unavailable`, `No Expiry`, `Provider Error`, `No Strike: <group>`, `No Quote: <group>`, `IV Unavailable: <group>`, `Invalid Target IV: <group>`), and `Spread Wide: <group>` when a bracket call is quoted more than $0.05 wide (it blanks nothing), joined by `; ` |

**The call to buy (0031).** The max in-the-money call is always the Largest ITM: the highest
strike below the close. A strike equal to the close is at the money and is not bought. A name is
an entry candidate only when both the Largest ITM and the Smallest OTM quote a bid-ask spread of
$0.05 or less, counted in cents. JSON `buy` names the contract, its target price, the groups
that failed the gate, and whether the row is a candidate.

Largest ITM is the highest strike below the close and Smallest OTM the lowest above it, on the
earliest listed expiry 10 or more sessions after the release; ATM is filled only when a strike
equals the close to the cent. Time is Act/252 and the rate is the risk-free proxy (FRED DTB3 with
a key, Ken French RF without, or `--risk-free`), converted to continuous compounding. A name
with an ex-dividend date between the run date and expiry is excluded, because Black-Scholes is
the American price only without one. The target price holds the spot at today's close. An
existing day's file is never replaced without `--overwrite`, and a day with no events still
writes the template with its two header rows. `--format json` adds the bid, ask, contract, the
prior ramps and their IV source; `--format csv` on stdout is a flat single-header table. Before
2.6.0 `--out` wrote `<run date>-options-scan-report.csv`; scripts that want CSV use
`--format csv` on stdout.

### The Position Tracker (`options position tracker`)

```bash
sobres options position tracker --out ~/sobres-reports    # the last closed session
sobres options position tracker --as-of 2026-10-21 --out ~/sobres-reports
```

It writes `<DIR>/<run date> - Position Tracker.xlsx` from the owner's Position Tracker
template: one row per paper position open on the run date (entered on or before it and not
closed by it, overdue ones included), sorted by earnings date. The columns are Ticker, the
underlying's close, the earnings date and `BO`/`AC`, the call (`AAPL 2026-11-06 105 C`), the
purchase price, the IV at purchase and target IV, and the call's closing mid and its IV on the
run date. `options position record` computes and saves the IV at purchase and target IV when you
record a position (0028's inversion at the entry session, plus the median IV ramp of the name's
last three earnings); positions recorded before 2.6.0 have them computed by the tracker, which
labels them `computed` in JSON and never writes them back. A value that cannot be filled is an
empty cell, and its reason (`No Quote`, `IV Unavailable`, `Dividend`, `Insufficient History`,
`Provider Error`) is in the `Notes` column of the table and JSON.

### The 12:00 and 15:00 checks (`options check`)

```bash
sobres options check --at 12:00    # exits
sobres options check --at 15:00    # exits; on S-1 the time exit
```

Entries are the report's: JSON `buy` says whether a row is bought at the close (both bracket
calls within $0.05 and the target above the closing mid) or why not (`excluded`, `no_quote`,
`spread_wide`, `no_projected_profit`), with the entry price, the take-profit (entry + 75% of
target minus entry) and the stop (70% of the entry). From the next session, the checks decide
each open paper position recorded under `max-itm-call`: `hold`, `take_profit`, `stop_loss`, or
`time_exit` at 15:00 on the session before the reaction, with the levels fixed when it was
recorded. Positions recorded before 2.8.0 or with `--strategy none` are `not_managed`. Each row
shows its quote's age in minutes (`age_min`); a quote more than 15 minutes old is labelled
`stale`. The check decides only: it never records a position or a closure and never
sends an order. Record an entry with `options position record` (it saves the strategy and the
target price, computed as the report did, or pass `--target-price`), and an exit with
`options position close`.

### The liquid universe and the `max-itm-call` backtest

```bash
sobres options liquid-universe --out runs/liquid-universe       # today's names within $0.05
sobres backtest strategy add strategies/max-itm-call-v1.toml
sobres backtest run max-itm-call-v1 --universe-file runs/liquid-universe/<date>.json --data-mode retrospective --out runs/backtest
```

`options liquid-universe` gates each name's Largest ITM and Smallest OTM calls on the earliest
standard monthly expiry 10 or more sessions out, on the last close, and writes the passing
tickers to `<out>/<date>.json`. It reads about three requests per name, checkpoints every 100
names, and resumes when run again after the request budget runs out. The backtest of
`max-itm-call-v1` requires that file and tests only its names. **The universe is chosen by
today's spreads**: names that were liquid in the past and are not now are left out, so results
may look better than live trading, and the report says so first. Each trade buys the fewest
whole contracts whose premium is at least $1,000. Fills pay $0.025 each way plus $0.65 per
contract per side. Without intraday quotes the run uses daily closes and labels every trade
`daily_close`.

**Sending the workbooks.** sobres does not send email. Attach the two files from the `--out`
directory to the email by hand.

**Run it daily on your machine**, after 16:30 New York time on weekdays, and the checks at
12:00 and 15:00 New York time (cron `0 12 * * 1-5` and `0 15 * * 1-5` in that time zone, or
two more Windows Task Scheduler triggers). The Massive key and the
database are local, so a cloud routine cannot run it.

- macOS, `launchd`: save as `~/Library/LaunchAgents/com.sobres.scan-report.plist`, then
  `launchctl load ~/Library/LaunchAgents/com.sobres.scan-report.plist`. The hour is local time;
  16:30 New York is 13:30 Pacific.

  ```xml
  <?xml version="1.0" encoding="UTF-8"?>
  <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
  <plist version="1.0"><dict>
    <key>Label</key><string>com.sobres.scan-report</string>
    <key>ProgramArguments</key><array>
      <string>/bin/sh</string><string>-lc</string>
      <string>sobres options scan-report --out "$HOME/sobres-reports"</string>
    </array>
    <key>StartCalendarInterval</key><array>
      <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>30</integer></dict>
      <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>30</integer></dict>
      <dict><key>Weekday</key><integer>3</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>30</integer></dict>
      <dict><key>Weekday</key><integer>4</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>30</integer></dict>
      <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>30</integer></dict>
    </array>
    <key>StandardErrorPath</key><string>/tmp/sobres-scan-report.log</string>
  </dict></plist>
  ```

- Linux, `cron` (`crontab -e`; cronie honours `CRON_TZ`):

  ```
  CRON_TZ=America/New_York
  30 16 * * 1-5  sobres options scan-report --out "$HOME/sobres-reports" 2>>"$HOME/sobres-reports/cron.log"
  ```

- Windows, Task Scheduler (the time is local; 16:30 Eastern):

  ```
  schtasks /Create /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 16:30 /TN "sobres scan report" /TR "sobres options scan-report --out %USERPROFILE%\sobres-reports"
  ```

A run on a holiday or weekend builds the last closed session's report; if that file already
exists it stops with exit 2 and leaves it unchanged. Claude Code users can run, check and
summarize the report with the project skill
[`.claude/skills/options-scan-report/SKILL.md`](../.claude/skills/options-scan-report/SKILL.md).

### The index and Yahoo throttling

The universe starts from an index: `--index nasdaq100` (default), `sp500`, or `all` (every
name on the earnings calendar). The index is applied before any per-name lookup and sent to
the earnings calendar as its ticker filter, so a default run asks Yahoo about roughly 100
names, not several hundred. `--tickers` is not narrowed by the index. The constituent lists
ship with sobres in `src/sobres/data/index_constituents.json`; every result that used one
prints its as-of date. Membership is as of that date, not point-in-time, so a backtest over
past windows misses names that have since left the index.

To refresh the lists after a rebalance (Nasdaq-100 each December, S&P 500 quarterly, plus
ad-hoc changes), run `python scripts/refresh_index_constituents.py` from a dev environment,
review the diff, and commit it with a CHANGELOG line. The script reads Wikipedia's
constituent tables and records the page revision it read.

Yahoo throttles by answering 429 or by stalling the connection. sobres retries both (a
history read times out after 30 seconds), skips a name that still fails, reports it as
`skipped` or `rate_limited`, and finishes the run. Fundamentals (market cap, sector, venue)
are cached for 7 days, so a retry only asks Yahoo for what is missing. If a run reports many
names as `rate_limited`, wait 15 to 60 minutes, then rerun or narrow with `--index` or
`--tickers`. Checking Yahoo with a bare `curl` is misleading: Yahoo answers 429 to curl's
default User-Agent even when yfinance, which presents a browser fingerprint, is served normally.

### Not yet run on real history

The code is complete and tested against recorded fixtures, but the bounded
historical run and its published report (task B6 in the change) wait on the
Massive subscriptions. Until then no performance number from this tool describes
real options trading, and the docs do not quote one.

## Verifying an install

```bash
sobres --version
sobres doctor --offline --format json
sobres data prices AAPL MSFT --start 2024-01-01 --format csv | head
```

If a command fails with a traceback rather than an actionable message, that is a
bug: open an issue with `--debug` output, redacting nothing of yours because the
tool already redacts keys.
