## ADDED Requirements

### Requirement: A division by a window keeps its decimals
The system SHALL convert `a / f(b) over (...)` as any other division, with the step of the arbitration proven for a division on this dialect, run-verified, and emulator-verified on Snowflake.

#### Scenario: The share of a total
- **WHEN** `n / sum(n) over ()` is converted for Postgres, and `n` is an integer
- **THEN** the result has decimals, as on BigQuery

### Requirement: A calendar is written on every target
`from unnest(generate_date_array(a, b)) as day`, by a number of days or weeks, SHALL be written by hand for each dialect, step 3 of the arbitration, run-verified, and emulator-verified on Snowflake. By month, or with a column in its bounds on ClickHouse and Snowflake, it SHALL be reported.

#### Scenario: Every day of a month
- **WHEN** a model reads `unnest(generate_date_array(date '2024-02-27', date '2024-03-02')) as day` and is converted for Postgres
- **THEN** it gives 5 days, February 29 included

### Requirement: A partition of BigQuery doesn't stop DuckDB
When the target is DuckDB, `migrate` SHALL remove `partition_by` when it is a dictionary, and `coexist` SHALL keep it for the source only. It changes how the table is stored, none of its rows. This is a hand-written rewrite, step 3 of the arbitration, run-verified on DuckDB. In a `.yml` file, it SHALL be reported.

#### Scenario: A table partitioned by month
- **WHEN** a model has `config(partition_by={'field': 'day', 'data_type': 'date', 'granularity': 'month'})` and is converted for DuckDB
- **THEN** the model is built, with the same rows as on BigQuery

### Requirement: No row before gives NULL
`lag` and `lead` without a default SHALL give NULL when there is no such row, whatever the column is. This is step 3 of the arbitration on ClickHouse, run-verified.

#### Scenario: The first row on ClickHouse
- **WHEN** `lag(id) over (order by id)` is converted for ClickHouse and `id` isn't Nullable
- **THEN** the first row gives NULL, not 0
