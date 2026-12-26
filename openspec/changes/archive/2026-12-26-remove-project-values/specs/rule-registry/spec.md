## ADDED Requirements

### Requirement: A built-in rule holds no value of one project
A built-in rule SHALL NOT hold a bucket, a path, a model, seed, source or column name, or a threshold taken from one
project. What depends on a project is a rule of that project, loaded from `dbt_portable.yml`.

#### Scenario: A source with a freshness threshold
- **WHEN** a source has `error_after: {count: 49, period: hour}` and the project is converted from BigQuery to DuckDB
- **THEN** no `external_location` is added

#### Scenario: A project rule
- **WHEN** a project declares a rule that adds an `external_location` to its own source
- **THEN** it is applied, and `rules list` shows it as the project's
