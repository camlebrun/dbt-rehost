## ADDED Requirements

### Requirement: A failed case blocks an automatic rewrite
When an abstract function has cases executed on the target, the system SHALL write SQL from an arbitration step (dbt macro, sqlglot or hand-written) only if that SQL passes them, with the tier `run-verified`, or `emulator-verified` on an emulator. When a step fails, the next SHALL be tried. This lookup SHALL be indexed by abstract function per dialect, never by pair.

#### Scenario: sqlglot returns another value
- **WHEN** sqlglot's SQL for `to_hex` fails its cases on the target and the hand-written SQL passes them
- **THEN** the hand-written SQL is written, with the tier `run-verified`

#### Scenario: No step passes
- **WHEN** every step fails its cases
- **THEN** the original SQL is unchanged and the finding is manual

### Requirement: No option forces an unproven rewrite
The system SHALL NOT offer an option that writes hand-written SQL whose cases were not executed on the target. That SQL, at the hand-written step and below `run-verified`, SHALL only be proposed in the report.

#### Scenario: Never executed on Snowflake
- **WHEN** the entry for `regex_contains` has no execution on Snowflake
- **THEN** the finding is manual and the report proposes the SQL

### Requirement: SQL that reads the same is checked too
Where execution showed that the same text returns another value on the target, the system SHALL report it and rewrite it: a division of integers, or a condition used as a column.

#### Scenario: Division of integers on Trino
- **WHEN** a model contains `a / b` and the target is Trino
- **THEN** `a` is cast to a DOUBLE

### Requirement: A float keeps its precision
`float64` SHALL NOT become a bare `decimal` on a dialect whose default scale drops decimals: Snowflake, Trino, ClickHouse and DuckDB.

#### Scenario: A latitude on DuckDB
- **WHEN** `cast(latitude as float64)` and its contract are migrated to DuckDB
- **THEN** both are written as DOUBLE, and 43.3055 is not rounded
