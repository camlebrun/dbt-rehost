## MODIFIED Requirements

### Requirement: Registered rules can be introspected
The system SHALL provide a `rules list` command that shows every currently registered rule (built-in and externally registered), including its support level and confidence-tier behavior.

#### Scenario: Listing shows both built-in and custom rules
- **WHEN** a user has registered one custom rule and runs `dbt-rehost rules list`
- **THEN** the output includes all built-in rules plus the custom one, distinguishable from each other

### Requirement: A built-in rule holds no value of one project
A built-in rule SHALL NOT hold a bucket, a path, a model, seed, source or column name, or a threshold taken from one
project. What depends on a project is a rule of that project, loaded from `dbt_rehost.yml`.

#### Scenario: A source with a freshness threshold
- **WHEN** a source has `error_after: {count: 49, period: hour}` and the project is converted from BigQuery to DuckDB
- **THEN** no `external_location` is added

#### Scenario: A project rule
- **WHEN** a project declares a rule that adds an `external_location` to its own source
- **THEN** it is applied, and `rules list` shows it as the project's
