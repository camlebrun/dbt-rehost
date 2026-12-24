## ADDED Requirements

### Requirement: 95 % on a real project
On `examples/fuel`, written in BigQuery with the shapes of a real project and converted with `migrate`, at least 95 % of the SQL expressions SHALL need nothing by hand, for each of the five other dialects. With `coexist` the rate MAY be lower, but a value SHALL NOT be wrong in either mode. A test SHALL fail below. The README SHALL give this rate next to the rates on the cases, and SHALL list apart what isn't an expression: SQL in Jinja strings, incremental strategies, files that can't be read.

#### Scenario: A target is under the floor
- **WHEN** 8 of 112 expressions are left to a human on Trino with `migrate`
- **THEN** the test fails, because the rate is 92.9 %

#### Scenario: Coexist is under the floor
- **WHEN** the same project has a rate of 90 % with `coexist`
- **THEN** the test passes, and what is left is reported

#### Scenario: A finding disappears
- **WHEN** an expression is no longer reported
- **THEN** it was executed on that target with the right value, or dbt itself writes it

### Requirement: The directions towards BigQuery are executed
The system SHALL execute on BigQuery the SQL converted from each of the five other dialects, and SHALL report the functions that were never executed there.

#### Scenario: A function without a case
- **WHEN** a DuckDB model goes to BigQuery with a function that no case has
- **THEN** it is reported as never executed

### Requirement: The promise of 95 % only covers what is proven
The promise covers `migrate` only. The README SHALL list the directions it covers, and say for each whether it is proven on the cases and the reference project (from BigQuery) or on the cases only (the others). A test SHALL fail when a listed direction is under 95 % on what proves it. A direction towards BigQuery SHALL NOT be listed before its cases were executed on BigQuery. `analyze` SHALL give the rate of the user's own project, per target, before anything is written.

#### Scenario: A direction falls under 95 %
- **WHEN** new cases bring Trino to 94 %
- **THEN** the test fails until the cases are proven or the direction leaves the list

#### Scenario: A project unlike the reference
- **WHEN** a user analyzes a project where 88 % of the expressions need nothing by hand
- **THEN** `analyze` says 88 %, and lists the rest with the reason
