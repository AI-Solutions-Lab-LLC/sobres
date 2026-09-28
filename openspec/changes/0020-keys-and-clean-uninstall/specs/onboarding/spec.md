# Onboarding

## MODIFIED Requirements

### Requirement: `sobres init` asks for every key that unlocks a capability

By default the guided walk SHALL cover the settings a user must supply themselves:
the FRED key, the Alpaca paper-trading pair and its environment, and the Massive
key. Every secret SHALL be read without echo. Every other declared setting SHALL
remain reachable with `--advanced` or `sobres config set`.

#### Scenario: Essential keys are asked by default
- **WHEN** `sobres init` runs in a terminal without `--advanced`
- **THEN** it SHALL prompt, in order, for `fred_api_key`, `alpaca_key_id`,
  `alpaca_secret_key`, `alpaca_environment` and `massive_api_key`, and for no
  other setting
- **AND** `trading_live_enabled` SHALL remain advanced

#### Scenario: Each key prompt sells the key and links where to get it
- **WHEN** the wizard reaches an essential secret setting
- **THEN** it SHALL print what the key unlocks and an `obtain:` line holding an
  `https://` URL of the page that issues the key, before the prompt

#### Scenario: Keys are never echoed
- **WHEN** the wizard or doctor prompts for a secret setting
- **THEN** the prompt SHALL hide the typed input and no output stream SHALL
  contain the value

### Requirement: Settings declare a tier

Each declared setting SHALL state whether it is advanced. Exactly the settings a
new user supplies themselves SHALL be non-advanced: since 0020 that is the FRED
key, the Alpaca pair and its environment, and the Massive key. This supersedes
0014's single essential setting.

#### Scenario: The user-supplied keys are essential
- **WHEN** the settings registry is inspected
- **THEN** the non-advanced settings SHALL be exactly `fred_api_key`,
  `alpaca_key_id`, `alpaca_secret_key`, `alpaca_environment` and
  `massive_api_key`, in that order, and each secret among them SHALL have a
  `pitch` and an `obtain` containing an `https://` URL

## ADDED Requirements

### Requirement: The Massive key is a declared, verifiable setting

`massive_api_key` (`SOBRES_MASSIVE_API_KEY`) SHALL be a secret setting with a
live validator, a doctor check, and a Secret Manager name.

#### Scenario: Massive key verified with one request
- **WHEN** the Massive key is verified
- **THEN** exactly one request SHALL go to `https://api.massive.com` carrying the
  key only in an `Authorization: Bearer` header, 200 SHALL be accepted, any other
  status SHALL be rejected naming it, and a transport error SHALL be reported
  without raising

#### Scenario: Massive key in cloud mode
- **WHEN** `secrets_backend` is `gcp`
- **THEN** `massive_api_key` SHALL map to the optional secret
  `sobres-api-key-massive-key` and SHALL never be written to the config file

### Requirement: The Alpaca pair is verified as a pair

A key id proves nothing alone, so the tool SHALL verify the key id and secret
together, with one authenticated request, wherever both are known.

#### Scenario: Wizard verifies the Alpaca pair
- **WHEN** both Alpaca keys are entered in the wizard and the user consents to
  verification
- **THEN** one `GET /v2/account` SHALL be sent to the chosen environment and its
  outcome printed

#### Scenario: Doctor verifies the Alpaca pair
- **WHEN** `sobres doctor` runs online with both Alpaca keys set
- **THEN** a `setting-live:alpaca_credentials` line SHALL report whether Alpaca
  accepted the pair, and SHALL be skipped when either key is unset

### Requirement: `sobres doctor` offers to collect missing keys

`sobres doctor` SHALL let a person at a terminal supply any essential key that is
unset, without echo, and SHALL never prompt when its output is meant for a program.

#### Scenario: Doctor prompts for missing keys in a terminal
- **WHEN** `sobres doctor` runs in a terminal with human output and an essential
  secret is unset, and the user accepts the offer
- **THEN** it SHALL prompt for each unset essential secret without echo, store the
  answers as `init` would, and report checks that reflect the stored values

#### Scenario: Doctor never prompts for machine output
- **WHEN** `sobres doctor` runs with `--format json`, `--format csv`, `--no-prompt-keys`,
  without a terminal, or through the API
- **THEN** it SHALL NOT prompt and stdout SHALL be unchanged
