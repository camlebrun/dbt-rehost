## ADDED Requirements

### Requirement: A complete project is measured from every source
The repository SHALL hold the example project written natively in each supported dialect, and a command SHALL
convert each of them once to each other dialect, build it, and compare its values. The results SHALL give, per direction,
the share of SQL expressions with nothing to do by hand, the tables built, and the values that differ.

#### Scenario: A direction that isn't from BigQuery
- **WHEN** the project written for Postgres is measured to ClickHouse
- **THEN** it is converted once, from the files written for Postgres, and its tables are compared to the ones Postgres gives

#### Scenario: A native project that is wrong
- **WHEN** a native project doesn't build on its own source
- **THEN** no rate is reported for its directions
