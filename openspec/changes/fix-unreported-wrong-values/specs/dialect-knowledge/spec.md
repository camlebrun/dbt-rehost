## ADDED Requirements

### Requirement: Each column is NULL next to a value
The rows of `conformance/cases.yml` SHALL hold, for each column, at least one row where it is NULL and another column isn't. A row that is NULL everywhere SHALL NOT be enough. A test SHALL fail otherwise.

#### Scenario: A blind spot
- **WHEN** a column is only NULL in the row where every column is NULL
- **THEN** a test fails and names the column

### Requirement: A shape that changes the result has its own evidence
Evidence SHALL be kept apart for arguments that change what a function does. A start of 0 in `substr` SHALL NOT use the evidence of another number. The key SHALL be an abstract function and a shape per dialect, never a pair.

#### Scenario: Position 0
- **WHEN** only `substr(s, 2, 3)` was executed on a target
- **THEN** `substr(s, 0, 2)` has no evidence there, and is reported

### Requirement: Common functions have a case
`min`, `max` and `count`, alone and over a window, `extract(week)`, and `unnest` of a list SHALL have cases executed on every target.

#### Scenario: A plain count
- **WHEN** a model contains `count(*)`
- **THEN** no finding says that it was never executed
