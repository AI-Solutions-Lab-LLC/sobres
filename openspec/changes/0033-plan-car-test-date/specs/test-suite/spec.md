## ADDED Requirements

### Requirement: Tests do not expire with the calendar

A test that passes a future goal date to a command with a minimum lead time SHALL use a date far
enough ahead that the test keeps passing for at least two years from when it was written.

#### Scenario: The calendar reaches a hard-coded goal date
- **WHEN** the suite runs within a month of a goal date a test passes to `plan car`
- **THEN** that test SHALL already use a later date, so the command does not refuse it
