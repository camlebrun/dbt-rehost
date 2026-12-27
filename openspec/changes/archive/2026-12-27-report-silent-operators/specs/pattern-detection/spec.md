## ADDED Requirements

### Requirement: An operator of Postgres the target doesn't run alike is warned
The system SHALL warn about an operator of Postgres that wasn't measured to give the same value on the target, inside a
call or not, unless the expression that holds it was written again from executed evidence.

#### Scenario: A JSON path inside a call
- **WHEN** a model contains `coalesce(payload::json #>> '{device,os}', 'unknown')` and is converted to DuckDB
- **THEN** the line is warned

#### Scenario: An operator both run alike
- **WHEN** a model contains `a @> b` and is converted to DuckDB
- **THEN** nothing is warned
