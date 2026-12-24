## ADDED Requirements

### Requirement: No silent wrong value from any source
From every source to every target, a conversion whose execution returned another value than the source SHALL be reported, and SHALL NOT be written. A test SHALL count these cases for each pair and fail above 0.

#### Scenario: Division from DuckDB to Trino
- **WHEN** a DuckDB model contains `a / b`, which reads the same on Trino
- **THEN** a finding is reported, because Trino drops the decimals of integers

#### Scenario: A test as a column on ClickHouse
- **WHEN** a ClickHouse model selects `startsWith(s, 'H')`, which is 0 or 1 there
- **THEN** it becomes a number on the target, and stays a condition in a WHERE

#### Scenario: Only the emulator says so
- **WHEN** a Trino model contains `d + interval '1' day`, goes to Snowflake, and the type of `d` is unknown
- **THEN** it is reported, because the emulator gives a TIMESTAMP and no real account was used

#### Scenario: Bytes instead of characters
- **WHEN** a Postgres model contains `upper(s)` and goes to ClickHouse
- **THEN** it is written `upperUTF8(s)`, or reported

### Requirement: A function never executed is reported
Between two dialects whose pair was measured, a function that no case executed with the right value SHALL be reported with that reason, and SHALL NOT be written. A pair that was never measured, such as any to BigQuery, SHALL be left as it was.

#### Scenario: No case has this function
- **WHEN** a DuckDB model contains `atan2(a, b)`, goes to Postgres, and no case has it
- **THEN** it is left as it is, and the report says `never executed from duckdb to postgres`

### Requirement: The rate is published per source and target
The system SHALL publish, for each executed pair, the share of cases that are right without hand work, manual, refused by the engine, or wrong.

#### Scenario: Reading the README
- **WHEN** a user wants to go from ClickHouse to Snowflake
- **THEN** the README gives the measured rate for that pair, not BigQuery's

#### Scenario: A name that takes a DATE or a TIMESTAMP
- **WHEN** a Trino model contains `date_trunc('month', d)` and goes to DuckDB
- **THEN** it is reported, because DuckDB returns a TIMESTAMP for a DATE

### Requirement: 95 % per source and target
With the types of the columns known, at least 95 % of the cases SHALL be right without hand work, for each source and target and for each of the two sets: the SQL this tool writes, and the SQL people write. A test SHALL fail below. The rate without types SHALL be published and SHALL NOT have a floor. No wrong value SHALL be accepted to raise a rate.

#### Scenario: One set is under the floor
- **WHEN** ClickHouse to Snowflake is at 97 % on the SQL this tool writes and at 88 % on the SQL people write
- **THEN** the pair is under the floor

#### Scenario: Not there yet
- **WHEN** a pair is under 95 %
- **THEN** its test is marked as an expected failure, and the mark fails as soon as the pair gets there

### Requirement: Two executed halves make a rewrite
When an expression has the shape of SQL executed on the source for a case, the system SHALL write the SQL executed on the target for the same case, with the arguments of the expression. When the meaning depends on the type of an argument, that type SHALL be known.

#### Scenario: From Trino to Postgres
- **WHEN** a Trino model contains `date_trunc('month', created)` and `created` is a DATE
- **THEN** Postgres gets `CAST(DATE_TRUNC('MONTH', created) AS DATE)`

#### Scenario: The type is unknown
- **WHEN** nothing says whether `created` is a DATE or a TIMESTAMP
- **THEN** it is reported

### Requirement: Types come from dbt's catalog
When `target/catalog.json` exists, the system SHALL read the types of the columns in it. A name with two different types in the catalog, or given again by an alias in the file, SHALL be unknown.

#### Scenario: The same name, two types
- **WHEN** `created` is a DATE in one table and a TIMESTAMP in another
- **THEN** its type is unknown and nothing is written from it

### Requirement: The order of NULLs is kept
In a window, and in a query with a LIMIT, the system SHALL write `nulls first` or `nulls last` when the source and the target don't put NULLs at the same end.

#### Scenario: A window from BigQuery to Trino
- **WHEN** a model contains `row_number() over (order by n)`
- **THEN** it becomes `row_number() over (order by n nulls first)`
