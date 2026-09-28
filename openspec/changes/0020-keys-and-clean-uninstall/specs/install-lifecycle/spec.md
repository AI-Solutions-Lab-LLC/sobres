# Install lifecycle

## ADDED Requirements

### Requirement: `sobres uninstall` removes the local footprint, then the package

pip runs no package code on uninstall, so the tool SHALL provide one command that
removes what it wrote on the machine and then removes itself with the installer
that installed it.

#### Scenario: Uninstall lists, confirms and removes
- **WHEN** `sobres uninstall` runs in a terminal and the user confirms
- **THEN** it SHALL first list every existing path it will remove: the config
  file, the SQLite database with its `-wal`, `-shm`, `-journal` and backup
  siblings, the log file and its rotations, and the default sobres directories
- **AND** SHALL remove exactly those paths
- **AND** SHALL then run the uninstall command for the detected installer

#### Scenario: Uninstall without a terminal needs --yes
- **WHEN** `sobres uninstall` runs without a terminal and without `--yes`
- **THEN** it SHALL remove nothing and exit 2 naming `--yes`

#### Scenario: Uninstall dry run removes nothing
- **WHEN** `sobres uninstall --dry-run` runs
- **THEN** it SHALL list the paths and the package command and change nothing

#### Scenario: Uninstall keeps the database on request
- **WHEN** `sobres uninstall --keep-data --files-only --yes` runs
- **THEN** the config file SHALL be removed and the database SHALL remain, and no
  package command SHALL run

#### Scenario: Uninstall never touches paths it does not own
- **WHEN** `SOBRES_CONFIG_FILE` points at a file in a directory holding other files,
  or `db_url` names a non-SQLite backend
- **THEN** only the named config file SHALL be removed, the other files and the
  directory SHALL remain, and the remote database SHALL be reported as not touched

#### Scenario: Uninstall is terminal only
- **WHEN** the uninstall command is invoked through the API
- **THEN** it SHALL be refused and nothing SHALL be removed

### Requirement: Upgrades keep configuration and data

An upgrade SHALL leave the config file and database in place and SHALL say so.

#### Scenario: Upgrade keeps config and data
- **WHEN** `sobres upgrade` completes
- **THEN** its message SHALL state that the config file and database were kept and
  SHALL name `sobres doctor` for any key the new version asks for
