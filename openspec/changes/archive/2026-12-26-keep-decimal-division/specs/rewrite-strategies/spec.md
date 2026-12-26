## ADDED Requirements

### Requirement: A decimal division that is cut is said towards DuckDB
The report SHALL say, from BigQuery, Postgres or Trino to DuckDB, that `round`, `floor`, `ceil` or a cast to integer
over a division or an average that may be of decimals can give another value, DuckDB computing it in floating point. It SHALL keep what was written and its confidence: it is run-verified behaviour, not an automatic fix.

#### Scenario: An average from Postgres
- **WHEN** a model contains `round(avg(amount), 2)` and is converted to DuckDB
- **THEN** it is listed in "Rewritten, but to check"

#### Scenario: A floor from BigQuery
- **WHEN** a model contains `floor(a / b)` and is converted to DuckDB
- **THEN** it is listed in "Rewritten, but to check"

#### Scenario: Floats
- **WHEN** a side of the division is floating point on the source
- **THEN** this requirement says nothing

#### Scenario: Another target
- **WHEN** the same model is converted to Trino
- **THEN** this requirement says nothing
