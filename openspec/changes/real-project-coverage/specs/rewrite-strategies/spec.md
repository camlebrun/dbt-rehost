## ADDED Requirements

### Requirement: QUALIFY is rewritten where it does not exist
When the target has no QUALIFY, the system SHALL write a subquery that filters on the window function, if the SELECT lists its columns and the result was executed on that target. Otherwise it SHALL report it.

#### Scenario: The last row per station, to Postgres
- **WHEN** a model contains `select a, b from t qualify row_number() over (partition by a order by b desc) = 1`
- **THEN** Postgres gets a subquery that returns the same rows

#### Scenario: Every column
- **WHEN** the same query selects `*`
- **THEN** it is reported, because the subquery would add a column

### Requirement: 95 % on a real project
On an example with the shapes of a real project, at least 95 % of the SQL expressions SHALL need nothing by hand, for each target. A test SHALL fail below. The README SHALL give this rate next to the rates on the cases, and SHALL list apart what isn't an expression: SQL in Jinja strings, incremental strategies, files that can't be read.

#### Scenario: A target is under the floor
- **WHEN** 8 of the 112 expressions are left to a human on Trino
- **THEN** the test fails, because the rate is 92.9 %

#### Scenario: A finding disappears
- **WHEN** an expression is no longer reported
- **THEN** it was executed on that target with the right value, or dbt itself writes it

### Requirement: The directions towards BigQuery are executed
The system SHALL execute on BigQuery the SQL converted from each of the five other dialects, and SHALL report the functions that were never executed there.

#### Scenario: A function without a case
- **WHEN** a DuckDB model goes to BigQuery with a function that no case has
- **THEN** it is reported as never executed

### Requirement: The promise of 95 % only covers what is proven
The README SHALL list the directions the promise covers, and a test SHALL fail when a listed direction is under 95 % on the cases or on the reference project. `analyze` SHALL give the rate of the user's own project, per target, before anything is written.

#### Scenario: A direction falls under 95 %
- **WHEN** new cases bring Trino to 94 %
- **THEN** the test fails until the cases are proven or the direction leaves the list

#### Scenario: A project unlike the reference
- **WHEN** a user analyzes a project where 88 % of the expressions need nothing by hand
- **THEN** `analyze` says 88 %, and lists the rest with the reason
