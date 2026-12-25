## ADDED Requirements

### Requirement: The types are read by the command that needs them
When the source isn't BigQuery, `migrate`, `coexist`, `diff` and `analyze` SHALL read in the source database the types of the models that have none, or whose file or macros changed since. No row SHALL be read. Types SHALL be indexed by abstract type per dialect, never by pair, and SHALL only choose between rewrites already proven: the arbitration step and the confidence tier don't change.

#### Scenario: A first migration
- **WHEN** `migrate --dialect-input postgres --target clickhouse --yes` is run on a project built on Postgres, without a types file
- **THEN** the types are read first, and the SQL is the same as after `dbt-portable types`

#### Scenario: Types already known
- **WHEN** every model has types and none changed
- **THEN** no connection is opened

#### Scenario: From BigQuery
- **WHEN** the source is BigQuery
- **THEN** no connection is opened for the types

### Requirement: Missing types never stop a migration
When the types can't be read, the command SHALL go on, SHALL leave by hand what depends on them, and SHALL say for how many models and why. It SHALL stop waiting for the database after a limit.

#### Scenario: The database is stopped
- **WHEN** `migrate` is run and the source database doesn't answer
- **THEN** the project is converted, the screen says that the types are unknown and how to read them, and the exit code is the one of a success

### Requirement: A dry run doesn't touch the project to read the types
With `--dry-run`, and for `diff` and `analyze`, the types SHALL be used without writing the types file or a temporary model in the project.

#### Scenario: A dry run on a clean repository
- **WHEN** `migrate --dry-run` reads the types of a project
- **THEN** no file of the project is created, changed or removed
