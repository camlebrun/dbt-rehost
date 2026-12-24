## ADDED Requirements

### Requirement: QUALIFY becomes a subquery
With `migrate`, when the target has no `QUALIFY`, the system SHALL write a subquery that computes the condition and an outer query that filters on it, and SHALL keep the rest of the text of the model. This is a hand-written rewrite, step 3 of the arbitration. It SHALL only be written for a source and a target where its cases were executed with the same rows, and SHALL carry the confidence of that execution: run-verified, or emulator-verified for Snowflake.

#### Scenario: The latest row of each group
- **WHEN** a model written for DuckDB ends with `select a, b from t where b > 5 qualify row_number() over (partition by a order by b desc) = 1` and the target is Postgres
- **THEN** the result has the same rows and exactly the columns `a` and `b`

#### Scenario: A condition on an alias
- **WHEN** a model contains `select a, row_number() over (partition by a order by b) as n from t qualify n <= 2`
- **THEN** the outer query filters on `n <= 2`, and `n` stays in the result
- **AND** from DuckDB or Snowflake, the report says to check that the table has no column `n`

#### Scenario: Jinja and comments
- **WHEN** the `from` is a `{{ ref('x') }}`, the `where` is in `{% if is_incremental() %}` and the columns have comments
- **THEN** they are written back unchanged

#### Scenario: A target that has QUALIFY
- **WHEN** the target is ClickHouse, DuckDB or Snowflake
- **THEN** the `QUALIFY` is left as it is

#### Scenario: A source that was never executed
- **WHEN** the cases were not executed for the source
- **THEN** the `QUALIFY` is reported, not rewritten

### Requirement: A QUALIFY that can't be proven is reported
The system SHALL report a `QUALIFY`, with its reason, and SHALL NOT rewrite it, when the subquery could return other rows or other columns: `select *`, a column without a name or a name given twice, `distinct`, `order by` or `limit` after it, a name of the condition that is also the alias of another expression, or Jinja that decides the columns. With `coexist` it SHALL always be reported.

#### Scenario: A limit after the filter
- **WHEN** a model contains `select a from t qualify row_number() over (partition by a order by b) = 1 order by a limit 2`
- **THEN** it is reported, because the limit applies to the rows that are kept

#### Scenario: Every column
- **WHEN** a model contains `select * from t qualify row_number() over (partition by a order by b) = 1`
- **THEN** it is reported, and the advice is to list the columns

#### Scenario: An alias that hides a column
- **WHEN** a model contains `select -a as a from t qualify row_number() over (order by a) = 1`
- **THEN** it is reported, because `a` isn't the same thing on every source

### Requirement: Rows that nothing tells apart are said
When every key of the `order by` of the window is also in its `partition by`, or when it has no `order by`, the system SHALL rewrite the `QUALIFY` and the report SHALL say that the source may keep any of these rows.

#### Scenario: Ordered by a key of the group
- **WHEN** a model contains `qualify row_number() over (partition by station_id, day order by day desc) = 1`
- **THEN** it is rewritten, and listed in "Rewritten, but to check"
