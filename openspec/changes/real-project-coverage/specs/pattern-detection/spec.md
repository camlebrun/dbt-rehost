## ADDED Requirements

### Requirement: A type that dbt gives is not a finding
A cast whose type is written by a dbt macro SHALL NOT be reported for its type.

#### Scenario: A cast to dbt.type_string()
- **WHEN** a model contains `cast(null as {{ dbt.type_string() }})`
- **THEN** nothing is reported, on any target
