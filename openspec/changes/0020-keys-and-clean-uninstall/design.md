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

`DoctorParams` gains two booleans, because the CLI generator derives flags from
the parameter model and a three-state flag does not survive that:

- `keys` (`--keys`, default off): ask for every essential key, including ones
  already set (the wizard's "replace it?" question guards those).
- `prompt_keys` (`--prompt-keys/--no-prompt-keys`, default on): in a terminal,
  after the checks, if any essential key is unset, ask once "N API keys not set
  (…). Enter them now? Typing is hidden." (default yes).

Neither prompts when `--format` is `json` or `csv`, when stdin is not a
terminal, or when the surface is the API. On any stored value, doctor resolves
the config again and re-runs the checks so the printed report reflects it. In
cloud mode doctor does not collect keys: `sobres doctor --cloud` already offers
each missing Secret Manager secret, and `--keys` says so.

Storage reuses init's code: `_prompt_setting` for the value and the 0600 file
writer. `--fix` keeps its meaning (safe repairs, never secrets). Keys are a
separate, explicit, consented step.

Secret fix hints across doctor now read `run: sobres doctor --keys (asked
without echo; or: sobres config set <key> <KEY>)`, so the first suggestion never
puts a key in shell history.

## Uninstall

pip gives packages no uninstall hook, so the cleanup is a command that runs pip
at the end rather than the other way round.

Targets, in the order printed:

1. the config file `ctx.config.path` (holds the keys);
2. the local Terraform workdir under the config directory (saved plans; remote
   state is in the project's bucket and is untouched);
3. the SQLite database named by `db_url` (default `<user-data-dir>/sobres.db`),
   with `-wal`, `-shm`, `-journal` siblings and `*.bak` backups written by the
   adapter, unless `--keep-data`;
4. the default config and data directories, if they are now empty;
5. `log_file` and its rotated `.1`. `.5` siblings, if set.

A non-SQLite `db_url` (PostgreSQL, Firestore) is listed as "not touched".
In cloud mode the command prints the teardown command instead of touching
anything remote.

Only paths that exist are listed. Deletion is by exact path: files are
unlinked, the Terraform workdir (created by `deploy cloud-run`) is removed as a
tree, and the two default `sobres` directories are removed only once they are
empty. A directory holding anything the command did not name stays. A custom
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
