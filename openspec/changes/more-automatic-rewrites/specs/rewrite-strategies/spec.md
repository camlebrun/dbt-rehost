## ADDED Requirements

### Requirement: SQL written by hand is only written where it was executed
When a function's value differs between the source and the target, the system SHALL write its own SQL only for a target where that SQL was executed. For any other target it SHALL leave the finding to a human and propose that SQL.

#### Scenario: Whole hours on DuckDB
- **WHEN** `migrate` to DuckDB rewrites `timestamp_diff(a, b, hour)`
- **THEN** the file contains `DATE_SUB('HOUR', b, a)`, which counts whole hours like BigQuery

#### Scenario: Proposed on Snowflake
- **WHEN** `migrate` to Snowflake finds `regexp_contains(a, r'x')`
- **THEN** the file is unchanged there, and the report proposes `(REGEXP_INSTR(a, 'x') > 0)`

### Requirement: `migrate` suggests native SQL
In `migrate`, the suggestion of a finding left to a human SHALL NOT be a dbt macro.

#### Scenario: No macro signature
- **WHEN** `migrate` leaves a `string_agg` to a human
- **THEN** the suggestion is SQL of the target, with the columns of the original expression

### Requirement: Functions only the source has are reported
The system SHALL report a BigQuery function the target doesn't have, even if sqlglot reads it the same on both.

#### Scenario: farm_fingerprint
- **WHEN** the target is Snowflake and a model calls `farm_fingerprint(a)`
- **THEN** it is reported as manual
