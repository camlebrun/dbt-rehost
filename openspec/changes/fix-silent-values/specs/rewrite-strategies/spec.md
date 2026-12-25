## ADDED Requirements

### Requirement: The letters of a date format are a text
The system SHALL write the letters of a date format that aren't a directive as a text on every target, never as a pattern. This is step 2 of the arbitration, or step 3 on Snowflake, run-verified, and emulator-verified on Snowflake. Evidence SHALL be per function per dialect, never by pair, and a format with letters SHALL need its own.

#### Scenario: An ISO timestamp
- **WHEN** `parse_timestamp('%Y-%m-%dT%H:%M:%SZ', x)` is converted for Postgres and `x` is `2023-09-11T05:44:10Z`
- **THEN** the result is 05:44:10

### Requirement: A result doesn't depend on the time zone of the session
A rewrite SHALL return the same value whatever the time zone of the session is. When the SQL of the source itself reads the session, it SHALL be reported. This is step 3 of the arbitration, run-verified.

#### Scenario: An epoch on Trino
- **WHEN** `unix_seconds(t)` is converted for Trino and run with a session in Paris
- **THEN** it returns the epoch of `t` read in UTC

### Requirement: A NUMERIC keeps its decimals
`cast(x as numeric)` SHALL keep at least 6 decimals on every target. The type is indexed by abstract type per dialect, never by pair. This is step 3 of the arbitration on ClickHouse, run-verified.

#### Scenario: A price on ClickHouse
- **WHEN** `cast('74.23' as numeric)` is converted for ClickHouse
- **THEN** the result is 74.23

### Requirement: A rounded division is said
From BigQuery, when `round` holds a division or an average, the report SHALL say that a value exactly halfway can be rounded to the other side, whatever step of the arbitration wrote it, and SHALL keep the confidence of that step.

#### Scenario: A discount
- **WHEN** a model contains `round(amount * (1 - percent / 100), 2)`
- **THEN** it is listed in "Rewritten, but to check"
