## ADDED Requirements

### Requirement: The meaning of a source's SQL comes from executed equivalences
For each source other than BigQuery, the system SHALL recognise an expression by its shape: SQL executed on the source, whose values are also those of the SQL executed on the target. Equivalences SHALL be indexed by meaning, with one version per dialect, never by pair.

#### Scenario: From ClickHouse to Snowflake
- **WHEN** a model contains `toStartOfMonth(created)`, `created` is a DATE, and it goes from ClickHouse to Snowflake
- **THEN** it is written with the SQL executed on Snowflake for `date_trunc(d, month)`

#### Scenario: Another kind of literal
- **WHEN** `n / 2` was executed on Postgres and a model contains `n / 2.0`
- **THEN** the equivalence isn't used, because the second keeps its decimals

#### Scenario: The meaning depends on a type
- **WHEN** a Postgres model contains `a / b` and nothing gives the type of `a`
- **THEN** the finding is manual

### Requirement: An equivalence is delivered only once executed
The system SHALL keep an equivalence for a dialect only when that engine returned the reference values on every row. The file delivered SHALL be written by `conformance/equivalents.py`, never by hand.

#### Scenario: An engine returns another value
- **WHEN** a line of `equivalents.yml` returns `''` where the reference is NULL
- **THEN** it is left out for this dialect, and the run prints both values

### Requirement: Each source has cases in its own SQL
The system SHALL keep, for each source, cases written as people write them on that dialect, with the functions all of them share. The expected values SHALL come from executing them on the source.

#### Scenario: A usual ClickHouse function
- **WHEN** the ClickHouse cases are listed
- **THEN** `toStartOfMonth`, `countIf`, `uniqExact`, `argMax` and `formatDateTime` are among them

### Requirement: Evidence names its source
Evidence SHALL say from which source it was obtained, and SHALL NOT count for another source unless both halves were executed. With Snowflake on either side, the confidence SHALL be `emulator-verified`.

#### Scenario: Proven from BigQuery only
- **WHEN** a rewrite was executed from BigQuery to Snowflake and never from Trino
- **THEN** from Trino it isn't `run-verified`
