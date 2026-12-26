# dialect-knowledge Specification

## Purpose
TBD - created by archiving change fix-unreported-wrong-values. Update Purpose after archive.
## Requirements
### Requirement: Each column is NULL next to a value
The rows of `conformance/cases.yml` SHALL hold, for each column, at least one row where it is NULL and another column isn't. A row that is NULL everywhere SHALL NOT be enough. A test SHALL fail otherwise.

#### Scenario: A blind spot
- **WHEN** a column is only NULL in the row where every column is NULL
- **THEN** a test fails and names the column

### Requirement: A shape that changes the result has its own evidence
Evidence SHALL be kept apart for arguments that change what a function does. A start of 0 in `substr` SHALL NOT use the evidence of another number. The key SHALL be an abstract function and a shape per dialect, never a pair.

#### Scenario: Position 0
- **WHEN** only `substr(s, 2, 3)` was executed on a target
- **THEN** `substr(s, 0, 2)` has no evidence there, and is reported

### Requirement: Common functions have a case
`min`, `max` and `count`, alone and over a window, `extract(week)`, and `unnest` of a list SHALL have cases executed on every target.

#### Scenario: A plain count
- **WHEN** a model contains `count(*)`
- **THEN** no finding says that it was never executed

### Requirement: Dates are also executed before 1970
Every case that reads a date or a timestamp SHALL run a second time with its dates before 1970, against BigQuery's own values.

#### Scenario: A type that starts in 1970
- **WHEN** a rewrite is right in 2024 and wrong in 1964
- **THEN** it isn't proven

### Requirement: Each dialect describes its own behaviour
The system SHALL hold, for each dialect, the SQL and the behaviour of each abstract function: arguments, result type, NULL handling, and any setting it depends on. Entries SHALL be indexed by abstract function per dialect, never by pair.

#### Scenario: Adding a dialect
- **WHEN** a dialect is added
- **THEN** one file is added for it, and no other dialect's file changes

### Requirement: Every fact carries its evidence
Each function SHALL have, per target, the engine, version and date that executed its cases. SQL without such evidence SHALL NOT be written by the hand-written step.

#### Scenario: Missing evidence
- **WHEN** a dialect has SQL for a function whose cases were never executed on it
- **THEN** the finding stays manual and the report proposes that SQL

### Requirement: The same cases run on every engine
The system SHALL keep one set of cases per abstract function, with inputs, expected value and expected type, and SHALL run it unchanged on each engine. Each set SHALL include NULL and the known differences between dialects.

#### Scenario: A difference is caught
- **WHEN** the SQL for `timestamp_diff` counts 1 hour from 10:59 to 11:01
- **THEN** the case fails, because BigQuery returns 0

### Requirement: Evidence expires
Evidence SHALL no longer count once the SQL of the entry or its cases have changed since the execution.

#### Scenario: Edited SQL
- **WHEN** the SQL of a `run-verified` entry is edited without running its cases again
- **THEN** the entry is no longer `run-verified`, and a test fails

### Requirement: The automatic rate is measured
The system SHALL measure, for each target, the share of a fixed list of common expressions that is rewritten automatically, and list the others with the reason. A test SHALL fail when an expression silently becomes manual or automatic.

#### Scenario: An expression becomes manual
- **WHEN** a change makes `date_trunc(d, month)` manual on Snowflake
- **THEN** a test fails and names it

### Requirement: An emulator is not the warehouse
Evidence from an emulator SHALL have its own tier, `emulator-verified`, below `run-verified`. A name only BigQuery has SHALL NOT be taken as portable because an emulator accepts it.

#### Scenario: BigQuery SQL accepted by the emulator
- **WHEN** the Snowflake emulator runs `unix_millis(t)` unchanged
- **THEN** the function is still reported, and rewritten for Snowflake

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

### Requirement: At least 95 % is automatic on every target
From BigQuery, the system SHALL rewrite without hand work at least 95 % of the functions of `conformance/cases.yml`, for each target. A function counts only if every one of its cases was executed and returned BigQuery's values. A test SHALL fail below that rate and SHALL list the manual functions.

#### Scenario: A target falls under the floor
- **WHEN** 161 of the 170 functions are proven on Trino
- **THEN** the test fails, gives the rate and names the 9 others

#### Scenario: A case is removed
- **WHEN** a function is removed from `cases.yml` to raise the rate
- **THEN** a test fails, because the number of functions went down

### Requirement: The rate never relaxes the proof
A rewrite whose cases were not executed, or returned another value, SHALL stay manual even if the target is below 95 %.

#### Scenario: Right on the documentation only
- **WHEN** the documentation says that `ltrim(s, 'H')` works on Snowflake and the emulator returns something else
- **THEN** the function stays manual and isn't counted

### Requirement: A TIME, a BYTES and an array keep their value
The rules for TIME, BYTES and arrays SHALL be tested with NULL, an empty text, an accent, midnight, and a result that crosses midnight.

#### Scenario: Crossing midnight
- **WHEN** `time_add(time '23:30:15', interval 1 hour)` is converted
- **THEN** the target returns `00:30:15`

### Requirement: A TIME is never replaced by another type
On a target without a usable TIME, the system SHALL rewrite an expression that only uses a TIME inside, and SHALL report one that returns a TIME.

#### Scenario: The TIME stays inside
- **WHEN** `format_time('%H:%M', cast(t as time))` goes to ClickHouse
- **THEN** it is written from the timestamp, without any TIME

#### Scenario: The TIME is the result
- **WHEN** `cast(t as time)` goes to ClickHouse
- **THEN** it is reported, and no text is written in its place

### Requirement: The campaigns don't run in UTC
The campaigns SHALL use a session whose time zone isn't UTC on every engine that allows it.

#### Scenario: A rewrite that reads the session
- **WHEN** a rewrite gives BigQuery's value only with a session in UTC
- **THEN** the campaign refuses it

