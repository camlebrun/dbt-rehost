## ADDED Requirements

### Requirement: An unknown type is never silent
When the type of a column decides whether an expression gives another value on the target without an error, and that type is unknown, the system SHALL report the expression.

#### Scenario: A number of seconds read as a timestamp
- **WHEN** a ClickHouse model contains `toUnixTimestamp64Milli(toDateTime64(a, 3, 'UTC'))` and the type of `a` is unknown
- **THEN** it is reported, as it is when `a` is known to be a number

#### Scenario: The source refuses any other type
- **WHEN** a DuckDB model contains `date_trunc('hour', a)`, which DuckDB refuses on a text, and the type of `a` is unknown
- **THEN** `a` is taken for a date or a timestamp, and the expression is not reported for its type

### Requirement: Jinja inside a Jinja string
The system SHALL read a Jinja block to its real end when a string in it contains `{{ }}`, and SHALL check the rest of the file.

#### Scenario: A post_hook with Jinja
- **WHEN** a model starts with `{{ config(post_hook="delete from {{ this }} where a < '{{ x }}'") }}`
- **THEN** the SQL after it is checked, and the block is written back unchanged
