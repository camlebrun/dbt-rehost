## ADDED Requirements

### Requirement: A construct of Postgres is rewritten when its values were executed
The system SHALL rewrite a construct of Postgres that the target can't run when the rewrite was executed on both engines
with the same values, step 3 of the arbitration, run-verified. Otherwise it SHALL leave it by hand with the reason.

#### Scenario: A declared precision
- **WHEN** a model casts a column declared `numeric(12, 2)` to `numeric` and is converted to DuckDB
- **THEN** it is written `decimal(12, 2)`

#### Scenario: No precision
- **WHEN** a model contains `price::numeric` and the source gives no precision
- **THEN** it is left by hand, with a suggested cast

#### Scenario: Nothing proven
- **WHEN** no rewrite of a construct gave the values of Postgres
- **THEN** it is left by hand, and said on screen
