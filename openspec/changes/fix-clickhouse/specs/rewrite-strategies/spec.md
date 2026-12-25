## ADDED Requirements

### Requirement: An alias never hides a column on ClickHouse
When a SELECT gives an expression the name of a column that it reads elsewhere, the system SHALL write this column with its table for ClickHouse, step 3 of the arbitration, run-verified. When the FROM holds several tables, it SHALL be reported.

#### Scenario: A column read after its alias
- **WHEN** `select n + 1 as n, n * 10 as m from t` is converted for ClickHouse
- **THEN** `m` is computed from the column, as on BigQuery

### Requirement: Dates before 1970 are kept on ClickHouse
Types SHALL be indexed by abstract type per dialect, never by pair, and a date or a timestamp SHALL be written with a type that holds the years 1900 to 2299. This is step 3 of the arbitration, run-verified.

#### Scenario: A date of birth
- **WHEN** `date_trunc(cast('1967-03-15' as date), month)` is converted for ClickHouse
- **THEN** the result is 1967-03-01

### Requirement: What ClickHouse refuses in a join is reported
An outer join whose condition compares two tables with anything but an equality SHALL be reported for ClickHouse, run-verified.

#### Scenario: The last rate before a day
- **WHEN** a model has `left join rates on a.currency = rates.currency and rates.valid_from <= a.day`
- **THEN** it is reported, and the advice names `asof left join`
