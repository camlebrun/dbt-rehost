# dialect-config Specification

## Purpose
How the dbt project, its profile and its dialects are found, without any hardcoded project or dialect.
## Requirements
### Requirement: Project root is resolved, never hardcoded
The system SHALL resolve the target dbt project's root directory from a `--project-dir` CLI option (default: current working directory), consistent with `dbt`'s own CLI convention, instead of a hardcoded path constant.

#### Scenario: Default project directory
- **WHEN** a command is invoked with no `--project-dir` option
- **THEN** the system resolves the project root to the current working directory

#### Scenario: Explicit project directory
- **WHEN** a command is invoked with `--project-dir /path/to/other/dbt/project`
- **THEN** the system resolves the project root to that path and reads its `dbt_project.yml`/`profiles.yml` from there

### Requirement: dbt profile resolution is data-driven
The system SHALL resolve the dbt profile name and its declared outputs by reading the target project's own `dbt_project.yml`/`profiles.yml`, never from a hardcoded profile name constant.

#### Scenario: Profile name not hardcoded
- **WHEN** the system probes a dialect for a project whose profile name differs from any name used in this system's own test fixtures
- **THEN** probing succeeds without requiring a code change

### Requirement: Dialect-to-profile-output resolution is by adapter type, not name matching
The system SHALL resolve a requested dialect (e.g. `snowflake`) to the first `profiles.yml` output whose `type:` matches that dialect, never by assuming the profile target *name* equals the dialect string.

#### Scenario: Profile output name differs from dialect
- **WHEN** a project's `profiles.yml` has an output named `prod` with `type: bigquery`
- **THEN** requesting dialect `bigquery` resolves to the `prod` output

### Requirement: Trino connector is explicit, required configuration
The system SHALL require an explicit connector identifier (e.g. `iceberg`, `hive`) when the resolved dialect is `trino`, and SHALL refuse to probe or generate Trino-targeted output without one.

#### Scenario: Trino requested without a connector
- **WHEN** a user requests dialect `trino` with no connector configured
- **THEN** the system raises a clear configuration error instead of silently assuming a connector

#### Scenario: Trino connector affects cache identity
- **WHEN** two profiles both resolve to dialect `trino` with the same adapter package version but different connectors
- **THEN** the system treats them as distinct cache entries and does not reuse one's probed results for the other

### Requirement: Dialect registry is open, not a fixed list of five
The system SHALL NOT reject or special-case a dialect solely because it is outside the initial verification set (BigQuery, Snowflake, Trino, DuckDB, Postgres, ClickHouse) — any dialect supported by both `sqlglot` and the user's installed dbt adapter SHALL be usable, with confidence tiering (see `type-function-probing`) reflecting how much verification has actually been done for it.

#### Scenario: Unverified dialect is usable but honestly labeled
- **WHEN** a user requests a dialect outside the five initially verified ones
- **THEN** the system proceeds using sqlglot/dbt macro resolution and labels resulting findings with the appropriate lower-confidence tier, rather than refusing to run

### Requirement: `doctor` validates environment and profile resolvability
The system SHALL provide a `doctor` command that checks the resolved project's environment — adapters installed, profiles resolvable — and reports actionable errors rather than deferring failures to a later command.

#### Scenario: Missing adapter is reported clearly
- **WHEN** `dbt-portable doctor` runs against a project whose `profiles.yml` references an adapter package that is not installed
- **THEN** the command reports which adapter is missing rather than letting a later `analyze`/`probe` call fail with an unrelated import error

### Requirement: `init` scaffolds project configuration
The system SHALL provide an `init` command that scaffolds the tool's own configuration (dialects in scope, per-dialect connector) for a target project, without requiring a user to hand-author it from scratch.

#### Scenario: Scaffolded config is immediately usable
- **WHEN** `dbt-portable init` is run in a dbt project directory
- **THEN** it writes a configuration file that later commands (`analyze`, `probe`, etc.) can resolve dialects/connectors from without further edits, for the common case

### Requirement: `dialects list` shows resolvable dialects for the project
The system SHALL provide a `dialects list` command showing every dialect resolvable for the current `--project-dir` (i.e. every `profiles.yml` output's `type:`), not a hardcoded five-dialect list.

#### Scenario: Listing reflects the actual project, not a fixed set
- **WHEN** `dbt-portable dialects list` is run against a project whose `profiles.yml` only declares `bigquery` and `duckdb` outputs
- **THEN** the output lists exactly those two dialects, not the full initial-verification set

