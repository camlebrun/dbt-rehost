## ADDED Requirements

### Requirement: The types of a seed are the ones of the target
The system SHALL convert a type written in the `column_types` of a seed when the target doesn't have this word, even if a cast gives the same type everywhere. Types SHALL be indexed by abstract type per dialect, never by pair. This is a hand-written rewrite, step 3 of the arbitration, run-verified on DuckDB, Postgres, Trino and ClickHouse, and emulator-verified on Snowflake.

#### Scenario: A key of BigQuery
- **WHEN** a seed has `column_types: {id: int64}` and the project is converted for Postgres
- **THEN** the type is `bigint`, and `dbt seed` creates the table

### Requirement: A second project is compared table by table
`examples/retail` SHALL be converted, built twice on each engine and compared with BigQuery. A table that isn't built SHALL be counted as left by hand only when the report names its model or one that it reads.

#### Scenario: Nothing was reported
- **WHEN** a model is refused by the target and neither it nor what it reads has a line left by hand
- **THEN** the campaign fails and names the model
