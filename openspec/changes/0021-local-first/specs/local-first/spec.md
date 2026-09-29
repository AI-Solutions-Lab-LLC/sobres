# Local-first

## ADDED Requirements

### Requirement: sobres ships no cloud code

The package SHALL register no command that deploys to or stores secrets in a
cloud provider, SHALL declare no cloud setting, and SHALL install no cloud
client library. The self-hosted Docker commands SHALL remain.

#### Scenario: No cloud commands are registered
- **WHEN** the command registry is loaded
- **THEN** no command SHALL be named `secrets.*` or `deploy.cloud_run.*`, the
  module `sobres.cloud` SHALL NOT exist, `doctor` SHALL have no `--cloud` flag
- **AND** `deploy.check`, `deploy.compose`, `deploy.env` and `deploy.health`
  SHALL be registered

#### Scenario: No cloud extra or dependency ships
- **WHEN** the package metadata and the frontend manifest are read
- **THEN** there SHALL be no `cloud` extra, no extra SHALL name a Google Cloud
  library, the frontend SHALL NOT depend on `firebase`, and `sqlite` SHALL be
  the only registered storage backend

### Requirement: A removed storage backend is refused with the way out

A `db_url` naming a backend that a release removed SHALL fail as a
configuration error (exit 3) that names the version that removed it and how to
return to the default SQLite database.

#### Scenario: A Firestore URL is refused with the way out
- **WHEN** `db_url` is `firestore://...` and a command opens storage
- **THEN** it SHALL exit 3 saying the backend was removed in 2.0.0, with the hint
  `sobres config unset db_url`
- **AND** `sobres doctor` SHALL report the same as a failing `db-url` line

### Requirement: Retired settings never break an upgrade

A setting a release removes SHALL be listed with that version. A config file
or environment written by an older version SHALL keep working.

#### Scenario: Retired settings in the config file do not break commands
- **WHEN** the config file holds retired keys such as `secrets_backend` and
  `gcp_project` beside a current key
- **THEN** commands SHALL run and resolve the current key from the file, and
  the retired keys SHALL appear in no setting listing
- **AND** a key that was never a setting SHALL still be a configuration error

#### Scenario: Retired environment variables are ignored
- **WHEN** `SOBRES_GCP_PROJECT`, `SOBRES_SECRETS_BACKEND` or
  `SOBRES_AUTH_BACKEND` is set
- **THEN** commands SHALL run as if it were unset

#### Scenario: Doctor names retired settings
- **WHEN** `sobres doctor` runs with retired keys in the config file
- **THEN** the `retired-settings` line SHALL be a warning naming each key with
  the version that removed it and `sobres config unset <key>` for each
- **AND** with no retired keys the line SHALL be ok

#### Scenario: Config unset removes a retired setting
- **WHEN** `sobres config unset` names a retired key
- **THEN** the key SHALL be removed from the config file and every other value
  SHALL be kept
- **AND** an unknown key that was never a setting SHALL still exit 3

### Requirement: Setup is always local

`sobres init` SHALL set up the local install without asking where sobres runs.

#### Scenario: Init asks no local-or-cloud question
- **WHEN** `sobres init` runs in a terminal
- **THEN** no prompt SHALL mention cloud, every declared setting SHALL be walked
  in order under `--advanced`, and `--mode` SHALL be rejected as a usage error
