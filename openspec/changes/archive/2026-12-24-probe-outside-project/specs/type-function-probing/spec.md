## ADDED Requirements

### Requirement: Probes don't depend on the models of the project
The system SHALL compile its probes in a temporary dbt project that has the name, the variables and the macros of the user's project, and none of its models, sources, seeds, snapshots or tests. It SHALL NOT write in the user's project to do so. Mappings stay indexed by abstract type per dialect, never by pair, and stay `compile-verified`.

#### Scenario: A macro that refuses the target
- **WHEN** a model calls a macro that raises a compiler error on Postgres, and the project is migrated to Postgres
- **THEN** the probes compile, and the other files are rewritten as usual

#### Scenario: A source that dbt refuses on the target
- **WHEN** the `database` of a source is undefined on ClickHouse
- **THEN** the probes compile

#### Scenario: A macro of dbt replaced by the project
- **WHEN** the project defines `postgres__type_string`, which reads a variable of `dbt_project.yml`
- **THEN** the probe gives the type written by that macro

#### Scenario: A macro of dbt replaced by a package
- **WHEN** `dbt_project.yml` has a `dispatch` for `dbt` that names a package
- **THEN** the probe uses the packages of the project, and gives the type written by the package

#### Scenario: Nothing is left behind
- **WHEN** a probe ends, with or without an error
- **THEN** no file was added to or changed in the user's project
