<p align="center">
  <img src="https://raw.githubusercontent.com/AI-Solutions-Lab-LLC/sobres/main/docs/assets/banner.svg" alt="sobres: test a portfolio, a strategy or a retirement plan on real data" width="100%">
</p>

**Lets individual investors test a portfolio, a strategy or a retirement plan on real market data and check whether the result holds up out of sample.**

[![CI](https://github.com/AI-Solutions-Lab-LLC/sobres/actions/workflows/ci.yml/badge.svg)](https://github.com/AI-Solutions-Lab-LLC/sobres/actions/workflows/ci.yml)
[![Release](https://github.com/AI-Solutions-Lab-LLC/sobres/actions/workflows/release.yml/badge.svg)](https://github.com/AI-Solutions-Lab-LLC/sobres/actions/workflows/release.yml)
[![CodeQL](https://github.com/AI-Solutions-Lab-LLC/sobres/actions/workflows/codeql.yml/badge.svg)](https://github.com/AI-Solutions-Lab-LLC/sobres/actions/workflows/codeql.yml)
[![PyPI](https://img.shields.io/pypi/v/sobres.svg)](https://pypi.org/project/sobres/)
[![Python](https://img.shields.io/pypi/pyversions/sobres.svg)](https://pypi.org/project/sobres/)
[![License](https://img.shields.io/github/license/AI-Solutions-Lab-LLC/sobres)](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/LICENSE)

## Why it matters

A portfolio that looks best on past prices, or a backtest tuned until it wins, usually fails on money
that has not been invested yet. Checking this means pulling prices, factor returns and exchange rates
from several sources, then writing the optimizer, the walk-forward test and the retirement simulation
yourself. sobres puts the data, the math and the checks behind one command line and a local web UI, so a
question like "does this allocation still work out of sample?" takes one command and a few minutes.
It is for research and education, not investment advice.

## What you can do with it

| You want to | sobres gives you |
|---|---|
| Pick weights for a portfolio | Max-Sharpe and other Markowitz weights with position caps, the whole efficient frontier, and a risk panel for any fixed weights |
| Know whether an optimizer works on new data | A walk-forward backtest that re-solves at each rebalance using only earlier prices |
| Tell alpha from factor exposure | CAPM and Fama-French 3 or 5 factor regressions, with momentum, and the alpha they leave |
| Find out when you can retire | Your financial independence number, years to get there, and a Monte Carlo success probability, plus house, car and education savings goals |
| Test a trading rule without fooling yourself | Named strategies replayed in retrospective mode on current provider data (point-in-time history is not built yet), with leakage guards, a spread of outcomes from the 5th to the 95th percentile, and the sample size needed to trust the edge |
| See what a foreign return was made of | The split of a return into company, currency and hedging effects, and goals restated at another country's price level |
| Rehearse trades before real money | Whole-share orders sized from a saved portfolio and sent to a broker's paper account by default |

## See it in action

A retirement check from the command line (run on sobres 2.8.0, seed 7 so the run repeats; abridged and reformatted from the CSV the command prints when piped):

```text
$ sobres plan retire --income 200000 --expenses 90000 --portfolio 400000 --seed 7
retire: amounts are (today's dollars)
withdrawal rate 4.00%: the 4% rule (Bengen 1994; Trinity study 1998)
simulation: montecarlo, 10000 paths, seed 7; success probability 42.8%
taxes are not modeled; every input is assumed after-tax
  savings_rate         0.55
  fi_number            2,250,000
  years_to_fi          12.2
  fi_date              2039-03-01
  success_probability  0.4284
  p50_balance          2,109,524
```

The rest of the commands, with runnable examples: [docs/QUICKSTARTS.md](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/docs/QUICKSTARTS.md).

## Get started

```bash
pip install sobres        # or: pipx install sobres
sobres init               # optional API keys, hidden input; every one is skippable
sobres doctor             # each check says what is wrong and how to fix it
sobres optimize markowitz --tickers AAPL MSFT NVDA JNJ XOM GLD --start 2015-01-01 --fill ffill --objective max_sharpe --max-weight 0.35
```

Prices, factors and exchange rates need no key. A free FRED key adds macro series and the live
risk-free rate. For the local web UI with the same commands, install `pip install "sobres[web]"`
and run `sobres open`. More commands are in [For developers](#for-developers).

## How it works

Every command is declared once in a registry. The command line, the HTTP API and the React web UI are
three views of that registry, so the UI cannot lack a CLI feature without a test failing. All math is
pure functions in `core/`, data comes from providers behind one SQLite cache, and the same file holds
saved portfolios and run history.

**Built with**
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Typer](https://img.shields.io/badge/Typer-000000?logo=typer&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-425CC7?logo=opentelemetry&logoColor=white)
![Ruff](https://img.shields.io/badge/Ruff-D7FF64?logo=ruff&logoColor=black)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?logo=githubactions&logoColor=white)

## Status and roadmap

In use: published on PyPI (14 releases, current 2.8.0), with CI on Linux, macOS and Windows. Trading
uses a paper account by default and live use is gated; real-money verification is the owner's step.
Shipped so far: data layer, portfolio optimization, factor analysis, goal planning, econometrics,
exchange rates and PPP, saved state, web UI, Docker, backtesting harness and broker execution.
Planned, not yet built: SEC filings intelligence (spec 0019) and Homebrew distribution. The
[roadmap](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/docs/ROADMAP.md) and the milestone list in [For developers](#milestones-and-specs) link each spec.

## For developers

### Install and keys

Install as in Get started, then:

```bash
sobres init                             # FRED, Alpaca and Massive keys (hidden input)
sobres doctor                           # every check tells you what's wrong and how to fix it
sobres update                           # pull the newest release; your config, keys and data are kept
```

`sobres init` shows, for each key, what it unlocks and the exact page that issues
it, then verifies it with one request. All three are free to start and every one
is skippable:

| Key | Unlocks | Get it |
|---|---|---|
| FRED | Macro series and the live risk-free rate | https://fredaccount.stlouisfed.org/apikeys |
| Alpaca (paper) | `sobres trade`, on simulated money by default | https://app.alpaca.markets/signup, then https://app.alpaca.markets/paper/dashboard/overview → API Keys |
| Massive | Stocks and options data and the earnings calendar for the pre-earnings options research ([0018](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0018-pre-earnings-options-poc)) | https://massive.com/dashboard/signup, then https://massive.com/dashboard/keys |

Missed one? `sobres doctor` offers every key that is still unset; `sobres doctor
--keys` re-enters them all.

To remove sobres completely, run `sobres uninstall` rather than `pip uninstall
sobres`. pip removes only the package; `sobres uninstall` also deletes the config
file holding your keys and the SQLite database, then runs pip for you
(`--dry-run` lists what it would remove). Details: [docs/INSTALLATION.md](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/docs/INSTALLATION.md#uninstall).

Homebrew requires a separate formula/tap; PyPI publishing alone does not enable
`brew install sobres`. Homebrew distribution is deferred.

That is the onboarding path, and it stays three commands as the tool grows.
`sobres doctor --fix` applies the safe repairs; `sobres upgrade` detects how you
installed and runs the matching upgrade. `sobres open` (needs `sobres[web]`) starts the web UI and puts
it in your browser, `sobres open doctor` goes straight to a view.

Or for development:

```bash
git clone https://github.com/AI-Solutions-Lab-LLC/sobres.git
cd sobres
pip install -e ".[dev]"
pre-commit install                  # optional: run CI's checks before each commit
```

> **One name everywhere:** the distribution, the import package, and the console
> script are all `sobres`, `pip install sobres`, `import sobres`, `sobres --help`.


### Quickstarts

Runnable walk-throughs for the data layer, optimization, factor analysis, goal planning, econometrics, named-strategy backtests, paper trading, exchange rates and PPP, saved state and the web UI are in [docs/QUICKSTARTS.md](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/docs/QUICKSTARTS.md).

### Milestones and specs

**Start here: [`openspec/project.md`](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/openspec/project.md)** for the architecture, then
the milestone plans in [`openspec/changes/`](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes).

| # | Milestone | Ships | State |
|---|---|---|---|
| [0000](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0000-release-engineering) | Release engineering | CI gate, version-gated PyPI publishing | Upload rehearsal/activation pending (#21) |
| [0001](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0001-foundation-data-and-cli) | Foundation | `init`/`doctor` onboarding, command registry, storage port, providers, currency, observability, `sobres data` | Done |
| [0002](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0002-portfolio-optimization) | **Portfolio optimization** | Returns, risk, Markowitz, frontier, backtest, risk parity | Done (R script re-run deferred; see `docs/allocation-lp-reference.md`) |
| [0003](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0003-local-persistence) | Local persistence | Saved portfolios, goals, run history, `sobres db` | Done |
| [0004](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0004-web-ui) | Web UI | FastAPI + React SPA derived from the registry, `sobres serve`, `sobres open` | Done (real-browser e2e tracked separately) |
| [0005](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0005-docker-distribution) | Docker | One image on Docker Hub, `sobres deploy` | Done |
| [0006](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0006-landing-page) | Landing page | Animated dark GitHub Pages site | Done, [live](https://ai-solutions-lab-llc.github.io/sobres/) |
| [0007](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0007-equity-factor-analysis) | Factor analysis | CAPM, Fama-French 3/5 + momentum | Done |
| [0008](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0008-goal-planning) | Goal planning | Retirement/FIRE, house, car, education, Monte Carlo | Done |
| [0009](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0009-econometrics-forecasting) | Econometrics | Joint VAR/BVAR price forecasts with held-out controls, GARCH volatility, stationarity diagnostics, robust regression | Done (elastic-net/boosted trees and the macro preset deferred) |
| [0010](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0010-currency-and-ppp) | Exchange rates & PPP | FX attribution, hedging, PPP-adjusted goals | Done |
| [0011](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0011-rebrand-sobres) | Rebrand | One name everywhere: `sobres` | Done (PyPI name reserved on first publish, #21) |
| [0016](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0016-broker-execution) | Broker execution | Saved portfolio → whole-share orders through a broker port; Alpaca adapter; paper first, live gated | Done (real-money verification is the owner's step, #22) |
| [0018](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0018-pre-earnings-options-poc) | Pre-earnings options POC | Point-in-time IV-ramp long-call backtest with a pre-registered sweep and Greeks attribution, a versioned candidate score and paper recommendations, all local | Implemented, except the real-history run (B6), which waits on the Massive data subscriptions |
| [0030](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0030-backtesting-harness) | Backtesting harness | Named strategies stored in SQLite with up to ten parameters, deterministic leakage-guarded replays, p5 to p95 outcomes, sample size and power, Optuna search with overfitting checks, markdown reports; every GICS sector in the options universe | 🚧 First slice implemented ([status](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/openspec/changes/0030-backtesting-harness/implementation-status.md)); sampling, report bundles and feasibility stops implemented; historical data and portfolio-based sequential inference remain gated |
| [0019](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0019-sec-filings-intelligence) | SEC filings intelligence | EDGAR provider, 10-K/10-Q/8-K/Form 4 item parsing, year-over-year risk-factor and MD&A change scores, local point-in-time retrieval (sqlite-vec), an LLM labeller behind a port, a point-in-time evidence study feeding the 0018 score | 📝 Proposed, not implemented |

### Run in Docker

sobres is local-first: it runs on your machine or on a server you control. The whole tool also runs from one container, see [docs/DEPLOYING.md](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/docs/DEPLOYING.md):

```bash
docker run -p 8787:8787 -v sobres:/data aisolutionslab/sobres serve --host 0.0.0.0
sobres deploy compose > docker-compose.yml     # generated from your resolved configuration
sobres deploy check                            # doctor's checks plus mount, bind, token, credentials
```

### Data sources

| Source | Key | Used for |
|---|---|---|
| [yfinance](https://github.com/ranaroussi/yfinance) | none | Prices, dividends, splits, fundamentals |
| [FRED](https://fred.stlouisfed.org/) | free | Risk-free rate, CPI, macro series |
| [Ken French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) | none | Fama-French 3/5-factor + momentum returns |
| [ECB reference rates](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) | none | Daily exchange rates |
| [World Bank ICP](https://data.worldbank.org/indicator/PA.NUS.PPP) / [OECD](https://data.oecd.org/conversion/purchasing-power-parities-ppp.htm) | none | PPP conversion factors and price levels |

The options research ([0018](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0018-pre-earnings-options-poc)) reads options chains, IV and Greeks and
the earnings calendar from Massive (Options Advanced plus the Benzinga earnings add-on); see
[docs/INSTALLATION.md](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/docs/INSTALLATION.md#4-pre-earnings-options-research).

Every provider, what it supplies, and its doctor line: [DATA.md](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/DATA.md).

Planned, not yet implemented ([0019](https://github.com/AI-Solutions-Lab-LLC/sobres/tree/main/openspec/changes/0019-sec-filings-intelligence)): SEC EDGAR (keyless, contact email
in the User-Agent) for filings; Anthropic (API key) for risk-factor labelling and
change summaries.

### Architecture

One rule, and everything follows from it:

```
              registry.py, every command declared once
                    │
adapters →  cli/ (Typer)  api/ (FastAPI)  frontend/ (React)   no business logic
math     →  core/         pure, I/O-free                      no network, no disk
I/O      →  data/         providers + SQLite                  no math
```

All math lives in `core/` as pure functions. The CLI, the HTTP API, and the web UI
are three renderings of one command registry, so "the UI has every CLI feature" is
a test that fails the build, not an intention. One SQLite file holds the cache,
saved portfolios, and run history, and is also the one thing Docker mounts. Full
detail: [`openspec/project.md`](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/openspec/project.md).

### Landing page

<https://ai-solutions-lab-llc.github.io/sobres/> is built from `site/` and deployed
by GitHub Actions on every push to `main` that touches it. Every figure on it is
recorded by `python site/scripts/record_figures.py` from real `sobres` runs, the
version and install commands are generated at build time, and the build fails on
a bundle over 150 KB, a Lighthouse score under 95, a third-party request, or a
stale command name.

### Development

```bash
pytest -m "not network"   # full suite, offline
pytest -m network         # live provider contract tests (run deliberately)
ruff check . && ruff format --check .
mypy
```

Tests never hit the network by default. Provider payloads are recorded as fixtures;
math is tested against hand-computed and textbook values.

#### CI

Every pull request runs lint, format, `mypy --strict`, and the test suite on
Python 3.11–3.13 (Linux) plus 3.12 on macOS and Windows, then builds the wheel
and sdist, installs the wheel into a clean environment and runs it, and audits
the dependency tree. CodeQL and Dependabot run alongside. One aggregated status
check, **All checks passed**, gates merges.

#### Releases

Releasing is a version bump. Change `__version__` in
`src/sobres/__about__.py`, add a `CHANGELOG.md` section, merge to `main`. The
pipeline re-runs the full gate on that commit and publishes using the
organization `PYPI_PROD` token, then tags, creates the GitHub release, and
pushes the container image. TestPyPI uses `PYPI_TEST`. Token uploads do not
produce PEP 740 attestations. Any push to `main` that doesn't change the
version publishes nothing, the declared version is the only gate.

See **[docs/RELEASING.md](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/docs/RELEASING.md)** for the one-time setup and the
failure playbook.

### Contributing

This project is spec-driven. Behavior changes start with an OpenSpec change under
`openspec/changes/`, proposal, spec delta, design, tasks, before implementation.
The spec delta is the contract; every scenario in it gets a test.

### History

This repository was `espin086/Stocks` and was rebuilt as `sobres` under AI Solutions Lab. The earlier R linear-programming scripts and `yfinance` pullers were kept under `legacy_code/` while the port was in progress and removed once it was complete; they remain in git history. The allocation LP they solved is documented in [`docs/allocation-lp-reference.md`](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/docs/allocation-lp-reference.md).

## License

MIT, see [LICENSE](https://github.com/AI-Solutions-Lab-LLC/sobres/blob/main/LICENSE).

## Disclaimer

sobres is a research and education tool. It is not investment advice, not a
recommendation to buy or sell any security, and carries no warranty of accuracy.
Data comes from third-party sources that may be delayed, revised, or wrong.
Backtested results are hypothetical and do not indicate future performance.
