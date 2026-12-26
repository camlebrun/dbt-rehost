## REMOVED Requirements

### Requirement: A decimal division that is cut is said towards DuckDB
**Reason**: the other direction and two other engines differ too.
**Migration**: replaced by "A decimal division that is cut is said between engines that divide differently".

## ADDED Requirements

### Requirement: A decimal division that is cut is said between engines that divide differently
The report SHALL say that `round`, `floor`, `ceil` or a cast to integer over a division or an average that may be of
decimals can give another value, when source and target differ and one of them isn't BigQuery, Postgres or Trino. It
SHALL keep what was written and its confidence: it is run-verified behaviour, not an automatic fix.

#### Scenario: From DuckDB
- **WHEN** a model contains `ceil(amount / 0.7)` and is converted from DuckDB to Postgres
- **THEN** it is listed in "Rewritten, but to check"

#### Scenario: Between exact engines
- **WHEN** the same model is converted from Postgres to Trino
- **THEN** this requirement says nothing

#### Scenario: Floats
- **WHEN** a side of the division is floating point on the source
- **THEN** this requirement says nothing
