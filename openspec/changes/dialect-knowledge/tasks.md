## 1. Foundation

- [x] 1.1 Define the format of the evidence and of the cases, and don't write SQL without evidence
- [x] 1.2 Turn the measured expressions into a fixed list, with a test on what is automatic per target
- [x] 1.3 Write the runner: same cases on any engine, results stored with version and date
- [x] 1.4 Make evidence expire when the SQL or a case changes

## 2. BigQuery and DuckDB

- [x] 2.1 Record BigQuery's values for each listed function, by execution rather than from its documentation
- [x] 2.2 Write the cases: ordinary, NULL, edges, result type
- [x] 2.3 Move `native.py` and `hardcoded.py` into the dialect entries (`_UNRELIABLE_NODES` stays in `sql_detector.py`: it is about sqlglot, for what has no case)
- [x] 2.4 Run the cases on DuckDB, including what is already automatic, and fix or withdraw what fails
- [x] 2.5 Confirm the expected values on BigQuery, if approved (open question 3)

## 3. Arbitration and report

- [x] 3.1 Gate the macro, sqlglot and hand-written steps on the cases
- [x] 3.2 Say in the report what differs or which evidence is missing
- [x] 3.3 Put the evidence in the JSON report

## 4. Snowflake

- [x] 4.1 Write the Snowflake rules
- [x] 4.2 Run the cases on the fakesnow emulator, with their own tier (decided instead of a script to paste)
- [ ] 4.3 Run them on a real Snowflake account (none available, open question 1)

## 5. Other engines, one pull request each

- [x] 5.1 Postgres: entries, container, execution
- [x] 5.2 Trino: entries, container, execution (open question 2 first)
- [x] 5.3 ClickHouse: entries, container, execution

## 6. Found by building a whole project

- [x] 6.1 Add the missing incremental strategy on Trino
- [x] 6.2 Write floats as DOUBLE on DuckDB
- [x] 6.3 Convert conditions used as a column on ClickHouse, and divisions of integers on Postgres and Trino
- [x] 6.4 Report QUALIFY, `* except`, SQL in Jinja strings, and the types on one line
- [x] 6.5 Cover `datetime`, `time`, JSON, bytes and arrays in the cases and in the contracts

## 7. Documentation

- [x] 7.1 Publish the rate per target, with what stays manual and why
- [x] 7.2 Explain in `CONTRIBUTING.md` how to add a function or a dialect
- [x] 7.3 Update `docs/arbitration.md`
