## Why

Four `plan car` tests failed on every platform from 2026-12-02. They pass `--by 2027-01-01`, and
`plan car` refuses a goal date less than a month away, so the hard-coded date turned into an error
as the calendar moved. A red suite blocks every pull request.

## What Changes

- `tests/cli/test_plan.py` and `tests/invariants/test_every_command.py` use `--by 2029-01-01` for
  the car goal, the same horizon style as the house test (`2029-06-01`).
- The assertions are unchanged; none depends on the goal date.

## Impact

- Two test files. No application code changes.
