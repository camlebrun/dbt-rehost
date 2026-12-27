## MODIFIED Requirements

### Requirement: `verify` command recompiles and diffs across all configured dialects
The system SHALL provide a `verify` command, CI-usable, that recompiles the project against every configured dialect and exits non-zero if any dialect's compiled output has drifted from the last verified state.

#### Scenario: verify is CI-usable
- **WHEN** `dbt-rehost verify` is run in a CI job against all configured dialects
- **THEN** it exits non-zero if any configured dialect's compiled output has drifted from the last verified state, and zero otherwise

### Requirement: `diff --out` persists a Markdown source-vs-fixed diff
The system SHALL provide a `diff --out <file>` command that writes a Markdown source-vs-fixed diff to disk, not only a console-rendered diff.

#### Scenario: diff produces a persisted artifact
- **WHEN** `dbt-rehost diff --out report.md` is run
- **THEN** a Markdown file is written containing the source-vs-fixed diff, not only a console-rendered diff

### Requirement: The types are read by the command that needs them
When the source isn't BigQuery, `migrate`, `coexist`, `diff` and `analyze` SHALL read in the source database the types of the models that have none, or whose file or macros changed since. No row SHALL be read. Types SHALL be indexed by abstract type per dialect, never by pair, and SHALL only choose between rewrites already proven: the arbitration step and the confidence tier don't change.

#### Scenario: A first migration
- **WHEN** `migrate --dialect-input postgres --target clickhouse --yes` is run on a project built on Postgres, without a types file
- **THEN** the types are read first, and the SQL is the same as after `dbt-rehost types`

#### Scenario: Types already known
- **WHEN** every model has types and none changed
- **THEN** no connection is opened

#### Scenario: From BigQuery
- **WHEN** the source is BigQuery
- **THEN** no connection is opened for the types
