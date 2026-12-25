## ADDED Requirements

### Requirement: BigQuery is a proven target
A rewrite toward BigQuery SHALL only be written when BigQuery returned the source's values for it. An `order by` without a
place for NULLs SHALL keep them at the end where the source has them.

#### Scenario: A window from DuckDB
- **WHEN** `row_number() over (order by n)` is converted from DuckDB to BigQuery
- **THEN** it is written `row_number() over (order by n is null, n)`
