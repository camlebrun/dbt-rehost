## ADDED Requirements

### Requirement: Dates are also executed before 1970
Every case that reads a date or a timestamp SHALL run a second time with its dates before 1970, against BigQuery's own values.

#### Scenario: A type that starts in 1970
- **WHEN** a rewrite is right in 2024 and wrong in 1964
- **THEN** it isn't proven
