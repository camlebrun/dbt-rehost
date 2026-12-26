# cli-packaging Specification

## Purpose
How dbt-portable is packaged, installed and started from the command line.
## Requirements
### Requirement: The tool is installable via pip as `dbt-portable`
The system SHALL be packaged with a `pyproject.toml` exposing a console-script entry point (`dbt-portable`), installable via `pip install dbt-portable` (or `pip install -e .` locally), with `dbt-core` as an optional extra rather than a hard runtime dependency.

#### Scenario: Editable install works end-to-end
- **WHEN** a developer runs `pip install -e .` in the package repo
- **THEN** the `dbt-portable` command becomes available on PATH and `dbt-portable --version` succeeds

#### Scenario: sqlglot-only usage without dbt-core installed
- **WHEN** `dbt-core` is not installed and only detection (no probing) is requested
- **THEN** the relevant commands still function, since sqlglot-based detection does not require `dbt-core`

### Requirement: `sqlglot` is a version that was measured
The package SHALL only accept the minor version of `sqlglot` that the stored results of `conformance/` were made with. Raising it SHALL come with a new run of the campaigns.

#### Scenario: An old version is installed
- **WHEN** `dbt-portable` is installed where `sqlglot` 28.0.0 is
- **THEN** pip replaces it with an accepted version, or refuses the installation

#### Scenario: The limit and the tests disagree
- **WHEN** the version installed in CI isn't one the package accepts
- **THEN** a test fails

### Requirement: `--no-types` keeps a command offline
`migrate`, `coexist`, `diff` and `analyze` SHALL accept `--no-types`: no connection is opened, and an existing types file is still used.

#### Scenario: A CI without a database
- **WHEN** `analyze --no-types` is run
- **THEN** no connection is opened, and the report says which models have no types

### Requirement: A command can be limited to one model
The CLI SHALL accept `--model NAME`, repeatable, and only read and write the files of these models.

#### Scenario: One model
- **WHEN** `migrate --target snowflake --yes --model fct_orders` is run
- **THEN** no other model is changed

#### Scenario: Unknown name
- **WHEN** no model has that name
- **THEN** the command fails and gives close names

### Requirement: `coexist` accepts `--rewrite-qualify`
`coexist`, and `diff` with `--mode coexist`, SHALL accept `--rewrite-qualify`, off by default. The help SHALL say that it also changes the SQL of the source.

#### Scenario: Off by default
- **WHEN** `coexist --target postgres --dry-run` is run on a model with a `QUALIFY`
- **THEN** the `QUALIFY` is not rewritten, and the finding names `--rewrite-qualify`

#### Scenario: With migrate
- **WHEN** `diff --mode migrate --rewrite-qualify` is run
- **THEN** the command stops with a message saying that `migrate` already rewrites it

