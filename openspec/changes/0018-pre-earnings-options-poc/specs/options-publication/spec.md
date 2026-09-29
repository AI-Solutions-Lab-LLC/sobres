# options-publication. delta (0018)

## ADDED Requirements

### Requirement: Shared research interface and explicit permissions

Commands SHALL be declared once and exposed through the CLI and the local API/UI
projections using the same model validation, numerical results and reason codes.

#### Scenario: OP1 Candidate evidence across surfaces
- **WHEN** a user inspects a candidate or recommendation via CLI table/json/csv or the local UI served by `sobres serve`
- **THEN** event/session, contract, quote as-of/delay, call mid and spread, score and its components, completed earnings-move history, IV/regime/technical features, eligibility reasons, max debit/loss, exit deadline, model version and historical evidence SHALL agree across surfaces
- **AND** unavailable inputs, the research label and the threshold's calibration state SHALL remain visible, with a disclaimer that does not corrupt machine-readable formats

#### Scenario: OP2 Terminal-only owner actions
- **WHEN** a request to the local API or UI tries `options promote` or `options threshold set`
- **THEN** it SHALL be rejected before any side effect, and the UI SHALL render no form for either command
- **AND** the same actions from the terminal SHALL record actor and reason

### Requirement: Durable versioned publication

Recommendation publication and owner model promotion SHALL write evidence
artifacts to the local artifact store first and SHALL atomically update durable
revision pointers in the local database only after those artifacts exist.

#### Scenario: OP3 Publish, promote and roll back
- **WHEN** an owner promotes a passing evaluated version or rolls back to a previously passing compatible version
- **THEN** the system SHALL pin the exact model/data/config evidence, record the actor/reason and create one logical model-change event
- **AND** a retraining run alone SHALL neither promote the model nor create a model-change event

#### Scenario: OP4 Revision, expiry and stale inputs
- **WHEN** a recommendation changes materially, expires, loses required fresh inputs or is invalidated by an event revision
- **THEN** `options recommendations --history` SHALL show the latest state and retained revision history
- **AND** expired/stale candidates SHALL not appear actionable, and the state change SHALL appear in the recommendation's retained history

#### Scenario: OP5 Crash during publication
- **WHEN** a process dies after the artifact files are written but before the revision pointer commits
- **THEN** readers SHALL see either the prior complete revision or the new complete revision, never a pointer to unverified content
- **AND** orphan cleanup SHALL recover without duplicate logical publication events

### Requirement: Secret privacy

Credentials SHALL never appear in results, logs, traces or saved reports at any
supported log level.

#### Scenario: OP6 Secret privacy
- **WHEN** commands, jobs or failures run at any supported log level
- **THEN** dummy sentinel credentials SHALL not appear in results, logs, traces or saved report files
- **AND** the Massive key SHALL be redacted in any provider URL or error message that carries it

### Requirement: The CLI stays primary and the local UI mirrors it

Every analysis the local UI shows SHALL be a registry command runnable from the
CLI with identical results, and every options view SHALL be derived from the
same declaration. The local UI SHALL remain optional.

#### Scenario: OP7 No analysis exists on only one surface
- **WHEN** the parity suite runs against the local API and UI
- **THEN** every options view SHALL map to a registry command and every non-terminal options command the UI renders SHALL have a route and a view
- **AND** the CLI and the local UI SHALL show identical numbers for the same inputs and as-of date

#### Scenario: OP8 The home page explains the shipped workflow and nothing more
- **WHEN** the landing page is built
- **THEN** its roadmap section SHALL name the pre-earnings research and the SEC filings features as not yet available until they ship, and once shipped its capabilities section SHALL describe the CLI-first local workflow and the minimum Massive plans it needs
- **AND** `docs/INSTALLATION.md` SHALL describe the pip install, the local UI and Docker, marking unshipped steps as planned
