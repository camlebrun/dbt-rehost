## ADDED Requirements

### Requirement: Types are read in the source database
The system SHALL provide a command that reads, in the source database, the types of the inputs, the CTEs and the result of each model, and stores them per model. It SHALL NOT read rows. `analyze` and `migrate` SHALL use them without a connection.

#### Scenario: A column made in a CTE
- **WHEN** a CTE contains `cast(raw_date as date) as d` and the model selects `date_trunc('month', d)`
- **THEN** `d` is known as a date, and the expression is rewritten without a human

#### Scenario: The same name in two models
- **WHEN** `station_id` is a text in one model and an integer in another
- **THEN** each model uses its own type

#### Scenario: The same name with two types in one model
- **WHEN** a model reads `station_id` as a text and gives it back as an integer
- **THEN** its type is unknown in that model

#### Scenario: A model changed since
- **WHEN** the compiled SQL of a model isn't the one that was described
- **THEN** its stored types are not used, and the report says so

### Requirement: Types without a database
When the types were not read in the database, the system SHALL use the `data_type` declared in the YAML of the project, then `target/catalog.json`. The report SHALL give the share of column references whose type is known.

#### Scenario: Only the YAML
- **WHEN** a project has no catalog and declares `data_type: date` for `price_date`
- **THEN** `price_date` is known as a date in the models that read that table
