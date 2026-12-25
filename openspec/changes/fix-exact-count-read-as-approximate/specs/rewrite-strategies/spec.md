## ADDED Requirements

### Requirement: An exact function is never written as an approximate one
When a source writes an approximate function of another warehouse with its exact function, the reverse reading SHALL NOT be
used: the exact function SHALL stay exact on every target.

#### Scenario: A distinct count from Postgres
- **WHEN** `count(distinct customer_id)` is converted from Postgres to any target
- **THEN** the written SQL counts exactly
