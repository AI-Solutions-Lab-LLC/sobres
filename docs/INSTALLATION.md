# Installation and deployment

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

Nothing here is investment advice. Every report the tool prints says so.

## 1. The CLI

Python 3.11 or newer.

### Install and set up

```bash
pip install sobres            # or: pipx install sobres   or: uv tool install sobres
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
| Massive (formerly Polygon.io) | `SOBRES_MASSIVE_API_KEY` | US stocks and options data for the pre-earnings options research ([0018](../openspec/changes/0018-pre-earnings-options-poc/)), in progress; the key is stored and verified now | Sign up at https://massive.com/dashboard/signup, then https://massive.com/dashboard/keys |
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

## Cloud deployment

Cloud deployment (Cloud Run, Firestore, Firebase sign-in) was removed in 2.0.0;
sobres is local-first. See #113 and #114.

## Verifying an install

```bash
sobres --version
sobres doctor --offline --format json
sobres data prices AAPL MSFT --start 2024-01-01 --format csv | head
```

If a command fails with a traceback rather than an actionable message, that is a
bug: open an issue with `--debug` output, redacting nothing of yours because the
tool already redacts keys.
