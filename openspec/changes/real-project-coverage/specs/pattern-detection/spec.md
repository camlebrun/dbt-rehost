## ADDED Requirements

### Requirement: A type that dbt gives is not a finding
A NULL cast to a type written by a `dbt.type_*()` macro SHALL NOT be left to a human, on any target. It SHALL NOT be reported where the target runs it as it is. Where the target refuses it, the system SHALL rewrite it. A column cast to such a type is still checked, because the type may differ: FLOAT has 4 bytes on DuckDB and 8 on Postgres.

#### Scenario: A cast to dbt.type_string()
- **WHEN** a model contains `cast(null as {{ dbt.type_string() }})`
- **THEN** nothing is reported to Postgres, DuckDB, Snowflake, BigQuery or Trino

#### Scenario: ClickHouse, where a type is not Nullable by default
- **WHEN** the same model goes to ClickHouse, which answers "Cannot convert NULL to a non-nullable type"
- **THEN** it becomes `CAST(NULL AS Nullable({{ dbt.type_string() }}))`, without a human

#### Scenario: A column cast to dbt.type_float()
- **WHEN** a DuckDB model contains `cast(a as {{ dbt.type_float() }})` and goes to Postgres
- **THEN** it is reported, with the two sizes, and left as it is
