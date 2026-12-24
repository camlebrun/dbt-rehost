## ADDED Requirements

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

### Requirement: An emulator's limit is written down
When a function is manual only because the emulator doesn't behave as the documentation says, the system SHALL record that reason with the official page.

#### Scenario: Reading why it is manual
- **WHEN** `ltrim(s, 'H')` is reported on Snowflake
- **THEN** the report says that it couldn't be executed on a real account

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
