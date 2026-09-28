# Installation and deployment

Three ways to run sobres, from the terminal outward. The CLI is the primary
surface and the source of every other one: the web UI, the API and the hosted
site are generated from the same command registry, so anything the website can
show, the CLI can compute, and the other way round.

| Path | For | Status |
|---|---|---|
| [1. The CLI](#1-the-cli) | Daily use on your own machine | Shipped (1.1.0; keys and uninstall in 1.3.0) |
| [2. The local web UI](#2-the-local-web-ui) | The same commands in a browser on your machine | Shipped (1.1.0) |
| [3. Docker](#3-docker) | Running it on a server you control | Shipped (1.1.0); see [DEPLOYING.md](DEPLOYING.md) |
| [4. Google Cloud from the CLI](#4-google-cloud-from-the-cli) | A hosted site for people who do not use the CLI, deployed by a human from their terminal | **Partly shipped** — OpenSpec [0018](../openspec/changes/0018-pre-earnings-options-poc/) waves D4a and D3: deploy, secrets and managed sign-in are in the CLI; the hosted runtime's jobs and artifacts (D2) and `deploy cloud-run test` (D4b) are not |

Nothing here is investment advice. Every report the tool prints says so.

## 1. The CLI

Python 3.11 or newer.

### Install and set up

```bash
pip install sobres            # or: pipx install sobres   or: uv tool install sobres
sobres --version
sobres init                   # local or cloud, then the API keys below, typed without echo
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
  where), never in the database, and redacted everywhere. In the cloud mode of
  section 4 it goes to Secret Manager instead and the file holds none.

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
| `cloud` | The Firestore storage adapter and Google sign-in verification for section 4 | `pip install "sobres[cloud]"` |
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
holding files it did not create, never touches a PostgreSQL or Firestore
database, and never touches Google Cloud; `sobres deploy cloud-run destroy`
owns that.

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

## 4. Google Cloud from the CLI

**Partly shipped.** The deployment tooling of OpenSpec 0018 wave D4a is in the
CLI: the cloud settings, `sobres doctor --cloud`, `sobres secrets set|list` and
`sobres deploy cloud-run check|plan|apply|destroy` with the Terraform module
that ships inside the package (`sobres/cloud/terraform/`). The module creates
the Firestore database (point-in-time recovery, daily managed backups kept 30
days, the composite indexes the adapter queries need) and points the Cloud Run
service and jobs at it with `SOBRES_DB_URL=firestore://<project>/<database>`;
the Firestore storage adapter behind the storage port (`sobres[cloud]`, in the
image) is what the service opens, and it passes the same conformance suite as
SQLite. Sign-in on the hosted site is managed (D3, ADR 0001): Firebase
Authentication with "Continue with Google" or an emailed sign-in link, verified
by the server, admitting only the addresses in `auth_allowlist` with an `owner`
or `viewer` role, and answering with the server's own signed HttpOnly session
cookie; the deployment token has no part in it. Still planned: the GCS
artifact adapter, durable Cloud Run Jobs with leases and the restricted
startup profile (D2, the rest of D3), and `deploy cloud-run test` /
`open --remote` (D4b).

Principles the design holds to:

- **A human deploys, from a terminal, through the CLI.** Nothing in CI applies
  infrastructure; the website cannot deploy itself (the `deploy cloud-run`
  mutations and `secrets set` refuse to run over HTTP). Terraform runs under
  `sobres deploy cloud-run` with your own `gcloud` identity; CI only runs
  `terraform fmt -check` and `terraform validate` with no credentials.
- **No secret is stored locally in cloud mode.** Secrets live in Secret Manager
  in your project. When one is missing, `sobres doctor --cloud` says which, and
  `sobres secrets set <setting>` asks for it without echo (or reads one line
  from a pipe) and forwards it from memory to
  `gcloud secrets versions add --data-file=-`. You are also asked at the two
  moments it matters: `sobres init` in gcp mode sends each key you type to
  Secret Manager instead of the file (and offers to move one it finds there),
  and `deploy cloud-run plan|apply` asks for any missing secret before it
  touches Terraform, saying where the value goes. Without a terminal both
  report the missing name with the fix instead. It never writes a value to disk,
  a flag, a log, a Terraform variable or state; `secrets set <setting> <value>`
  is refused, and so is `config set` of a secret while `secrets_backend` is
  `gcp`.
- **Your project, typed every time.** Every `deploy cloud-run` command takes
  `--project <id>` and never reads it from a setting, a variable or a file, so
  nothing can deploy into a project nobody typed; the id is validated, and one
  that disagrees with a configured `gcp_project` is refused. `SOBRES_GCP_PROJECT`
  and `SOBRES_GCP_REGION` have no defaults: `doctor --cloud` and `secrets` use
  the setting (or `--project` as an override), and a missing value is an exit-3
  error naming the fix, raised before `gcloud` or Terraform is touched.
- **Plan, then apply that plan.** `plan` writes a saved plan beside your config
  file (`<config dir>/terraform/<env>/`) with its resource summary and the state
  serial; `apply` applies exactly that file and refuses a missing, stale or
  already-applied plan, local state, or another environment's plan.
- **Destroy protects data.** `destroy` removes compute, schedules, identities
  and secret bindings after you type the project id back. The artifact bucket,
  backup bucket and Firestore database go only with `--include-data`, a
  verified export whose checksum is recorded, and a second typed confirmation.
  The state bucket always stays.
- **All local, or all cloud.** The wizard's first answer decides both where
  keys live and where state lives. Cloud mode keeps no SQLite database on the
  machine: portfolios, runs and cached data belong to the hosted profile's
  Firestore database, and a local state command says so and points at
  `sobres init --mode local`, unless `SOBRES_DB_URL` names that Firestore
  database, in which case the local CLI works against the same state with
  your application-default credentials. A SQLite database still configured in
  cloud mode is a failing doctor line.
- **One doctor, before and after.** `deploy cloud-run check` (and
  `doctor --cloud`) runs the prerequisites, then, once an apply has been
  recorded, the running service and its image against the last apply, the
  health endpoint, whether the *runtime* identities hold access to each bound
  secret, the jobs' last executions, the schedules' state, and Terraform drift
  since the apply. Every failing line names the command that fixes it.
- **The CLI stays primary.** The hosted site is for people who do not use the
  CLI; it exposes the same registry commands (minus terminal-only mutations).

Prerequisites: a Google Cloud project with billing, the `gcloud` CLI
authenticated (`gcloud auth login` and `gcloud auth application-default login`),
and Terraform 1.9 or newer (below 2.0). The deployment commands drive the two
binaries and need no extra; `pip install "sobres[cloud]"` (included in
`sobres[all]`) adds the Firestore SDK, which a local `sobres` needs only to open
the hosted database directly (`SOBRES_DB_URL` from `deploy cloud-run apply`'s
`db_url` output).

```bash
# 1. Choose cloud in the wizard: it asks for your project id and region (no defaults),
#    sets secrets_backend = gcp, and sends each key you type to Secret Manager
sobres init                                    # first question: [l]ocal or [c]loud
#    or, by hand:
sobres config set gcp_project <your-project-id>
sobres config set gcp_region us-central1
sobres config set secrets_backend gcp        # the config file will hold no secrets

# 2. Readiness: gcloud auth, project, Terraform version, state bucket, secrets by name, IAM
sobres doctor --cloud
#   cloud:state-bucket         fail  ... missing → create it once with the bootstrap module: ...
#   cloud:secret:fred_api_key  fail  sobres-api-key-fred-key missing → run: sobres secrets set fred_api_key

# 3. Add the missing secrets; each prompt is no-echo and goes straight to Secret Manager
sobres secrets set fred_api_key
sobres secrets set session_signing_key         # signs browser sessions; generate: python -c "import secrets; print(secrets.token_urlsafe(32))"
sobres secrets list                            # names and version numbers only, never values

# 3b. Who may sign in, and the Firebase browser key (public configuration, not a secret).
#     In the Firebase console for the same project: enable Google and Email link
#     (passwordless) sign-in, add a web app and copy its apiKey; after the first apply,
#     add the service host (outputs: sign_in.authorize_host) to the authorized domains.
sobres config set auth_allowlist you@example.com:owner,them@example.com   # viewer is the default role
sobres config set firebase_web_key <apiKey from the Firebase console>

# 4. Provision through Terraform: plan, review, apply exactly that plan
sobres deploy cloud-run check --project <your-project-id> --env poc   # preflight, limits, costs
sobres deploy cloud-run plan  --project <your-project-id> --env poc --image aisolutionslab/sobres@sha256:<digest>
sobres deploy cloud-run apply --project <your-project-id> --env poc   # prints the Terraform outputs
sobres deploy cloud-run check --project <your-project-id> --env poc   # now also: service, health,
                                                                      # runtime secret access, jobs,
                                                                      # schedules, drift

# 5. Planned (D4b): test the remote instance from your machine, open it in your browser
# sobres deploy cloud-run test --env poc
# sobres open --remote poc

# 6. Tear down compute; data resources survive unless --include-data is confirmed twice
sobres deploy cloud-run destroy --project <your-project-id> --env smoke
sobres deploy cloud-run destroy --project <your-project-id> --env smoke --include-data --export backup.db
```

What Terraform creates and what it costs are in the 0018
[hosting notes](../openspec/changes/0018-pre-earnings-options-poc/hosting.md);
`deploy cloud-run check` restates the workload envelope and the cost assumptions
before any spend. The planning target is $0–5 per month before market data,
which is an estimate and not a cap.

## Verifying an install

```bash
sobres --version
sobres doctor --offline --format json
sobres data prices AAPL MSFT --start 2024-01-01 --format csv | head
```

If a command fails with a traceback rather than an actionable message, that is a
bug: open an issue with `--debug` output, redacting nothing of yours because the
tool already redacts keys.
