## ADDED Requirements

### Requirement: `coexist` can write QUALIFY for every dialect
With `coexist --rewrite-qualify`, when a target has no `QUALIFY`, the system SHALL write the subquery of `migrate` once, for the source and every target. This is a hand-written rewrite, step 3 of the arbitration. It SHALL only be written when the cases were executed with the same rows on the source and on every target of the run, and SHALL carry the lowest confidence among them: run-verified, or emulator-verified when Snowflake is one of them.

#### Scenario: One text for all
- **WHEN** a model written for DuckDB with a `QUALIFY` is converted with `coexist --rewrite-qualify --target postgres --target trino`
- **THEN** the file holds one `SELECT` without `QUALIFY` and without a condition on `target.type` around it
- **AND** it gives the same rows on DuckDB, Postgres and Trino

#### Scenario: A dialect that was never executed
- **WHEN** the cases were not executed on one dialect of the run, the source included
- **THEN** the `QUALIFY` is reported, and the report names this dialect

#### Scenario: The source could answer differently
- **WHEN** a model written for DuckDB or Snowflake contains `select a, row_number() over (partition by a order by b) as n from t qualify n = 1`
- **THEN** it is reported, because the source filters on a column `n` if the table has one

#### Scenario: Every target has QUALIFY
- **WHEN** the source is BigQuery and the targets are DuckDB and ClickHouse
- **THEN** the `QUALIFY` is left as it is

#### Scenario: A second run
- **WHEN** `coexist --rewrite-qualify` is run again on its own output
- **THEN** the file is unchanged

## MODIFIED Requirements

### Requirement: A QUALIFY that can't be proven is reported
The system SHALL report a `QUALIFY`, with its reason, and SHALL NOT rewrite it, when the subquery could return other rows or other columns: `select *`, a column without a name or a name given twice, `distinct`, `order by` or `limit` after it, a name of the condition that is also the alias of another expression, or Jinja that decides the columns. With `coexist` it SHALL also be reported for a name that needs quotes when the dialects of the run don't write them the same way, and it SHALL be reported unless `--rewrite-qualify` is given.

#### Scenario: A limit after the filter
- **WHEN** a model contains `select a from t qualify row_number() over (partition by a order by b) = 1 order by a limit 2`
- **THEN** it is reported, because the limit applies to the rows that are kept

#### Scenario: Every column
- **WHEN** a model contains `select * from t qualify row_number() over (partition by a order by b) = 1`
- **THEN** it is reported, and the advice is to list the columns

#### Scenario: An alias that hides a column
- **WHEN** a model contains `select -a as a from t qualify row_number() over (order by a) = 1`
- **THEN** it is reported, because `a` isn't the same thing on every source

#### Scenario: A name in quotes
- **WHEN** a model written for BigQuery contains ``select id as `my col` from t qualify row_number() over (partition by g order by id) = 1`` and is converted with `coexist --rewrite-qualify --target postgres`
- **THEN** it is reported, and the advice is to give a plain alias

#### Scenario: Quotes that aren't needed
- **WHEN** the same model is written with `` `Total` `` and converted with `migrate` or `coexist --rewrite-qualify`
- **THEN** the inner and the outer query both write `Total` without quotes
