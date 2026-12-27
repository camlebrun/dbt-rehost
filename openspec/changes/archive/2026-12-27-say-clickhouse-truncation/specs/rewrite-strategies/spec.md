## ADDED Requirements

### Requirement: A truncated decimal division is said for ClickHouse
The report SHALL say that ClickHouse drops decimals of a decimal division, when it is the source or the target. It SHALL
keep what was written: it is run-verified behaviour, not an automatic fix.

#### Scenario: A third
- **WHEN** a model contains `amount / 3` with a decimal `amount` and is converted from Postgres to ClickHouse
- **THEN** it is listed to check

### Requirement: An average of decimals is said for Trino
The report SHALL say that Trino rounds the average of a decimal to the decimals of the column, when it is the source or
the target, run-verified.

#### Scenario: An average price
- **WHEN** a model contains `avg(price)` with a decimal `price` and is converted to Trino
- **THEN** it is listed to check
