## ADDED Requirements

### Requirement: `migrate` says whether dbt reads the converted project
After a rewrite with `migrate`, with `--dry-run` or `--yes`, the system SHALL ask dbt to parse the converted project on the target, without a connection. When dbt refuses it, the system SHALL still give its findings and its report, and SHALL show the message of dbt, with the file and the macro it names. This SHALL NOT change the automatic rate or the exit code.

#### Scenario: A macro to complete
- **WHEN** `migrate --target postgres --dry-run --report report.md` runs on a project with a macro that refuses Postgres
- **THEN** the command ends without an error, the report lists the findings of the other files, and its section on dbt names the macro and the model that calls it

#### Scenario: Only the first refusal is known
- **WHEN** dbt refuses the project
- **THEN** the report says that dbt stops at the first error, and that there may be others

#### Scenario: What the migration fixes isn't reported
- **WHEN** a source has the `database` of a BigQuery project, and the target is ClickHouse
- **THEN** the report says that dbt reads the converted project

#### Scenario: The project is ready
- **WHEN** dbt parses the converted project without an error
- **THEN** the report says so in one line

### Requirement: The `database` of a source is accepted by every target
When it converts a source that has a `database`, the system SHALL write a value that dbt accepts on the target, including ClickHouse, whose profile has no `database`. It is a hand-written rewrite, step 3 of the arbitration, `compile-verified`.

#### Scenario: To ClickHouse
- **WHEN** a source has `database: my-project` and the project is migrated to ClickHouse
- **THEN** dbt parses the project, and `source()` gives the schema and the table

#### Scenario: Already conditional
- **WHEN** a source has `database: "{{ 'my-project' if target.type == 'bigquery' else target.database }}"`, as this tool wrote it before
- **THEN** it is made acceptable to ClickHouse too
