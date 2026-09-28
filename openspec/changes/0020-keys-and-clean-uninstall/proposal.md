---
change: 0020-keys-and-clean-uninstall
depends_on: [0014-onboarding-defaults, 0016-broker-execution, 0018-pre-earnings-options-poc]
status: implemented
---

# Every key asked for up front, and an uninstall that leaves nothing behind

## Outcome

A new user runs `sobres init` and is asked, without echo, for every key that
unlocks something: FRED (macro data and the live risk-free rate), the Alpaca
paper-trading pair (`sobres trade`), and Massive (market and options data for
the pre-earnings options work in 0018). Each prompt says what the key buys, links
the page where the key is issued, and verifies it with one request. `sobres
doctor` on a terminal offers the same prompts for any key still missing, so an
upgrade that introduces a key does not need a second setup pass.

Removing sobres removes its footprint: `sobres uninstall` deletes the config file
(which holds the API keys), the SQLite database and its backups, and the log file,
then runs the uninstall command for whichever installer put sobres on the machine.

```bash
$ pip install sobres && sobres init        # FRED, Alpaca pair, Massive: asked, hidden, verified
$ pip install --upgrade sobres             # config and database kept; migrations apply on next run
$ sobres doctor                            # "2 API keys are not set. Enter them now?"
$ sobres uninstall                         # lists every path, asks, deletes, then pip uninstall -y sobres
```

## Why

- Trading (0016) shipped behind two advanced settings, so the default `init`
  never mentioned it. Users found out from the README, or not at all.
- 0018 proposed `SOBRES_MASSIVE_API_KEY` but nothing declared it, so there was no
  supported way to store or check the key.
- `pip uninstall sobres` removes the package and nothing else. The config file
  with the API keys and the database stay in the user directories until someone
  goes looking. For a tool that stores brokerage credentials, that is the wrong
  default to leave undocumented.

## What changes

1. `alpaca_key_id`, `alpaca_secret_key` and `alpaca_environment` join
   `fred_api_key` as essential (non-advanced) settings. A new essential secret
   setting `massive_api_key` (`SOBRES_MASSIVE_API_KEY`) is declared with a live
   validator, a doctor line, and a Secret Manager name
   (`sobres-api-key-massive-key`, optional, not yet bound to the runtime).
2. `Setting` gains `pitch`: one or two sentences on what the key unlocks,
   printed by the wizard above the prompt. Every essential key's `obtain` is a
   direct URL to the page that issues it.
3. After the Alpaca secret is entered, the wizard verifies the pair against
   `/v2/account` for the chosen environment. `sobres doctor` gains
   `setting-live:alpaca_credentials`, the same check.
4. `sobres doctor`, run in a terminal with human output, offers to prompt for
   every unset essential secret, stores the answers the way `init` would
   (config file, or Secret Manager in cloud mode), and re-runs the checks.
   `--keys` re-enters all of them; `--no-prompt-keys`, `--format json|csv`, a
   pipe, and the API never prompt.
5. `sobres uninstall` (terminal only): lists what it will remove, requires
   confirmation (`--yes` to skip), removes it, then runs `pip uninstall -y
   sobres`, `pipx uninstall sobres` or `uv tool uninstall sobres`. `--keep-data`
   keeps the database; `--files-only` skips the package step; `--dry-run` lists
   and exits. Cloud resources are never touched.
6. `sobres upgrade` says the config and database were kept and points at
   `sobres doctor` for any new key.
7. Installation docs, README quickstart and the landing page's install steps
   cover the three keys and the uninstall path. A root `DATA.md` lists every
   data provider, its key, and its doctor line.
8. Upgrade and uninstall run argv lists rather than a string split on spaces,
   so an interpreter under a path with a space (`My Drive`) works.

## Non-goals

- A hook inside `pip uninstall`. Wheels have no uninstall hooks (PEP 427 and
  PEP 376 define none; pip executes no package code on uninstall), so the only
  honest mechanism is a command that runs before pip. The docs say so.
- The Massive data adapter. 0018 owns it. This change stores and verifies the
  key so the adapter can land without another onboarding change.
- Deleting Secret Manager secrets, buckets or the Firestore database on
  uninstall. `sobres deploy cloud-run destroy` owns cloud teardown.

## Risks

- Asking for three more keys lengthens the first `init`. Every prompt is still
  skippable with Enter, and the skip line says what stops working.
- Deleting user data is irreversible. The command lists exact paths first, and
  refuses to run without a terminal unless `--yes` is given. It deletes only
  sobres-owned paths: the configured config file, a SQLite file the configuration
  names with its sidecars and backups, the log file, and the default directories
  once empty. Never a directory holding files it did not name.
- Sales copy in the wizard must not claim an unshipped capability (non-negotiable
  4). The Massive pitch says what the key is for and that the options research
  using it is in progress.
