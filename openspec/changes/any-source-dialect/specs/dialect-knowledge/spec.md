## ADDED Requirements

### Requirement: A reader gives the meaning of a source's SQL
For each source other than BigQuery, the system SHALL turn an expression into the BigQuery expression with the same values, then use the rules of the target. Readers SHALL be indexed by source, never by pair.

#### Scenario: From ClickHouse to Snowflake
- **WHEN** a model contains `toStartOfMonth(d)` and goes from ClickHouse to Snowflake
- **THEN** it is read as `date_trunc(d, month)` and written with Snowflake's proven rule

#### Scenario: The meaning depends on a type
- **WHEN** a Postgres model contains `a / b` and nothing gives the type of `a`
- **THEN** the finding is manual, and the report shows the version for integers and the one for decimals

### Requirement: Each source has cases in its own SQL
The system SHALL keep, for each delivered source, at least 60 functions as that dialect's documentation writes them. The expected values SHALL come from executing them on the source.

#### Scenario: A usual ClickHouse function
- **WHEN** the ClickHouse cases are listed
- **THEN** `toStartOfMonth`, `countIf`, `uniqExact`, `argMax` and `formatDateTime` are among them

### Requirement: Evidence names its source
Evidence SHALL say from which source it was obtained, and SHALL NOT count for another source unless the chain from that source was executed.

#### Scenario: Proven from BigQuery only
- **WHEN** a rewrite was executed from BigQuery to Snowflake and never from Trino
- **THEN** from Trino it isn't `run-verified`
