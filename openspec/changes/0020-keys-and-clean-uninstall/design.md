# Design

## Keys as essential settings

The registry stays the one declaration. `advanced=False` on the three Alpaca
settings and on the new `massive_api_key` puts them in the default walk, in
declaration order: FRED, Alpaca key id, Alpaca secret, Alpaca environment,
Massive. `alpaca_environment` defaults to `paper`, so Enter keeps the safe
account. `trading_live_enabled` stays advanced: addressing a live account is a
deliberate second step, never part of setup.

`Setting.pitch: str | None` carries the benefit copy. The wizard prints it
between the description and the `obtain` line. Doctor does not print it; doctor
lines stay one line each.

`obtain` values are URLs a user can open and act on:

| Setting | obtain |
|---|---|
| `fred_api_key` | https://fredaccount.stlouisfed.org/apikeys (free account) |
| `alpaca_key_id` | https://app.alpaca.markets/signup, then https://app.alpaca.markets/paper/dashboard/overview → API Keys |
| `alpaca_secret_key` | shown once next to the key id when it is generated |
| `massive_api_key` | https://massive.com/dashboard/signup, then https://massive.com/dashboard/keys |

Rejected: a hard-coded "keys" list in `init.py`. It would drift from the
registry the moment a key is added.

## Massive validator

`sobres.data.massive.validate_api_key(value, client=None)` sends one
`GET https://api.massive.com/v3/reference/tickers?limit=1` with
`Authorization: Bearer <key>`. The key goes in a header, never the query
string, so it cannot reach an access log or an error message through the URL.
200 is accepted; 401 and 403 are rejected with the status; a transport error
is "could not reach Massive". Never raises. Same shape as the FRED validator.

## Alpaca pair verification

`validate_live` sees one value, and a key id alone proves nothing. The pair
check is a separate function over the resolved config. It is used in two places:

- the wizard, right after `alpaca_secret_key` is answered (and after the
  environment question, if both are asked), with consent, like every live
  check;
- a doctor check `setting-live:alpaca_credentials` (network), skipped when
  either half is missing, calling `brokers.alpaca.validate_credentials`.

## Doctor offers the prompts

`DoctorParams` gains `keys: bool | None` (`--keys/--no-keys`). Resolution:

- `--no-keys`, `--format json|csv`, a non-terminal stdin, or `surface != "cli"`:
  never prompt.
- `--keys`: prompt for every unset essential secret, even if none are
  "missing" by doctor's standard.
- default on a terminal with human output: after the checks, if any essential
  secret is unset, ask once "N API keys are not set (…). Enter them now?"
  (default yes). On yes, walk those settings with the wizard's own prompt
  function, store, and re-run the checks so the printed report reflects them.

Storage reuses init's code paths: `_prompt_setting` for the value, the file
writer at 0600 in local mode, `_cloud_secret` in gcp mode. `--fix` keeps its
meaning (safe repairs, never secrets). Keys are a separate, explicit, consented
step.

## Uninstall

pip gives packages no uninstall hook, so the cleanup is a command that runs pip
at the end rather than the other way round.

Targets, in the order printed:

1. the config file `ctx.config.path` (holds the keys), and the default config
   directory if the file lived there and nothing else remains in it;
2. the local Terraform workdir under the config directory (saved plans; remote
   state is in the project's bucket and is untouched);
3. the SQLite database named by `db_url` (default `<user-data-dir>/sobres.db`),
   with `-wal`, `-shm`, `-journal` siblings and `*.bak` backups written by the
   adapter, unless `--keep-data`;
4. the default data directory, if it is now empty;
5. `log_file` and its rotated `.1`. `.5` siblings, if set.

A non-SQLite `db_url` (PostgreSQL, Firestore) is listed as "not touched".
In cloud mode the command prints the teardown command instead of touching
anything remote.

Only paths that exist are listed. Deletion is by exact path: files are
unlinked, and only the two default `sobres` directories are removed with their
contents (they are created by and named for this tool). A custom
`SOBRES_CONFIG_FILE` removes that file only, never its directory.

Package step: `UNINSTALL_COMMANDS[detect_installer()]`:
`<python> -m pip uninstall -y sobres`, `pipx uninstall sobres`,
`uv tool uninstall sobres`. The container has no package step (remove the
container and its volume; the message says so). On Windows the running
`sobres.exe` is locked, so the command prints the pip line instead of running it.

The command is `terminal_only` (no API use) and `emits_data=False`.
`--dry-run` makes it safe for the invariant suite.

Rejected:
- Deleting at import time when the package is missing. Nothing of ours runs
  after pip removes the code.
- A `pip uninstall` wrapper script on PATH. It would shadow pip and surprise
  people.
- Removing whole parent directories chosen by the user. One typo in
  `SOBRES_CONFIG_FILE` could point it at a home directory.

## Upgrade

No behavior change beyond the message. The config file and database are outside
`site-packages`, so pip never touches them; migrations are forward-only and run
on first use. The message now says that and suggests `sobres doctor` for keys a
new version asks for.
