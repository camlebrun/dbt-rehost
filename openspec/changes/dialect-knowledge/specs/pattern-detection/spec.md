## ADDED Requirements

### Requirement: A missing incremental strategy is detected
For a target whose adapter appends by default, the system SHALL report an incremental model that has a `unique_key` and no `incremental_strategy`, and SHALL write `merge` for that target. When a YAML file of the project sets a strategy, or when the model isn't known to be incremental, it SHALL only report it.

#### Scenario: Migration to Trino
- **WHEN** a model has `materialized='incremental'` and `unique_key='id'` only
- **THEN** `migrate --target trino` adds `incremental_strategy='merge'`

### Requirement: SQL that can't be rewritten is still reported
The system SHALL report `QUALIFY` and `* except (...)` on the targets that don't have them, SQL held in a Jinja string, and contract types without a reliable equivalent.

#### Scenario: SQL in a Jinja string
- **WHEN** a model contains `{{ my_macro("ifnull(a, b)") }}` and the target is Trino
- **THEN** a manual finding names `ifnull`, and the file is unchanged

### Requirement: Every form of column type is read
Seed types SHALL be rewritten whether `column_types` is written on one line or several, and contract types such as `datetime` or `array<string>` SHALL be translated.

#### Scenario: Types on one line
- **WHEN** a seed has `column_types: {a: string, b: float64}` and the target is DuckDB
- **THEN** both types are translated
