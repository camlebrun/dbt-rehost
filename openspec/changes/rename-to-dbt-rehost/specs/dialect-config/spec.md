## MODIFIED Requirements

### Requirement: `doctor` validates environment and profile resolvability
The system SHALL provide a `doctor` command that checks the resolved project's environment — adapters installed, profiles resolvable — and reports actionable errors rather than deferring failures to a later command.

#### Scenario: Missing adapter is reported clearly
- **WHEN** `dbt-rehost doctor` runs against a project whose `profiles.yml` references an adapter package that is not installed
- **THEN** the command reports which adapter is missing rather than letting a later `analyze`/`probe` call fail with an unrelated import error

### Requirement: `init` scaffolds project configuration
The system SHALL provide an `init` command that scaffolds the tool's own configuration (dialects in scope, per-dialect connector) for a target project, without requiring a user to hand-author it from scratch.

#### Scenario: Scaffolded config is immediately usable
- **WHEN** `dbt-rehost init` is run in a dbt project directory
- **THEN** it writes a configuration file that later commands (`analyze`, `probe`, etc.) can resolve dialects/connectors from without further edits, for the common case

### Requirement: `dialects list` shows resolvable dialects for the project
The system SHALL provide a `dialects list` command showing every dialect resolvable for the current `--project-dir` (i.e. every `profiles.yml` output's `type:`), not a hardcoded five-dialect list.

#### Scenario: Listing reflects the actual project, not a fixed set
- **WHEN** `dbt-rehost dialects list` is run against a project whose `profiles.yml` only declares `bigquery` and `duckdb` outputs
- **THEN** the output lists exactly those two dialects, not the full initial-verification set
