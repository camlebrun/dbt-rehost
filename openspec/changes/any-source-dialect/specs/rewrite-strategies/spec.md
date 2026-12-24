## ADDED Requirements

### Requirement: No silent wrong value from any source
From every source to every target, a conversion whose execution returned another value than the source SHALL be reported, and SHALL NOT be written. A test SHALL count these cases for each pair and fail above 0.

#### Scenario: Division from DuckDB to Trino
- **WHEN** a DuckDB model contains `a / b`, which reads the same on Trino
- **THEN** a finding is reported, because Trino drops the decimals of integers

#### Scenario: Bytes instead of characters
- **WHEN** a Postgres model contains `upper(s)` and goes to ClickHouse
- **THEN** it is written `upperUTF8(s)`, or reported

### Requirement: The rate is published per source and target
The system SHALL publish, for each executed pair, the share of cases that are right without hand work, manual, refused by the engine, or wrong.

#### Scenario: Reading the README
- **WHEN** a user wants to go from ClickHouse to Snowflake
- **THEN** the README gives the measured rate for that pair, not BigQuery's

#### Scenario: A name that takes a DATE or a TIMESTAMP
- **WHEN** a Trino model contains `date_trunc('month', d)` and goes to DuckDB
- **THEN** it is reported, because DuckDB returns a TIMESTAMP for a DATE

### Requirement: 95 % per source and target
Once the reader of a source is delivered, at least 95 % of its cases SHALL be right without hand work on each target. A test SHALL fail below. Lowering the number of wrong values SHALL come before raising the rate.

#### Scenario: Not there yet
- **WHEN** a pair is under 95 %
- **THEN** its test is marked as an expected failure, and the mark fails as soon as the pair gets there
