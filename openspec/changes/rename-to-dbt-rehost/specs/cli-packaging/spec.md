## RENAMED Requirements

- FROM: `### Requirement: The tool is installable via pip as `dbt-portable``
- TO: `### Requirement: The tool is installable via pip as `dbt-rehost``

## MODIFIED Requirements

### Requirement: The tool is installable via pip as `dbt-rehost`
The system SHALL be packaged with a `pyproject.toml` exposing a console-script entry point (`dbt-rehost`), installable via `pip install dbt-rehost` (or `pip install -e .` locally), with `dbt-core` as an optional extra rather than a hard runtime dependency.

#### Scenario: Editable install works end-to-end
- **WHEN** a developer runs `pip install -e .` in the package repo
- **THEN** the `dbt-rehost` command becomes available on PATH and `dbt-rehost --version` succeeds

#### Scenario: sqlglot-only usage without dbt-core installed
- **WHEN** `dbt-core` is not installed and only detection (no probing) is requested
- **THEN** the relevant commands still function, since sqlglot-based detection does not require `dbt-core`

### Requirement: `sqlglot` is a version that was measured
The package SHALL only accept the minor version of `sqlglot` that the stored results of `conformance/` were made with. Raising it SHALL come with a new run of the campaigns.

#### Scenario: An old version is installed
- **WHEN** `dbt-rehost` is installed where `sqlglot` 28.0.0 is
- **THEN** pip replaces it with an accepted version, or refuses the installation

#### Scenario: The limit and the tests disagree
- **WHEN** the version installed in CI isn't one the package accepts
- **THEN** a test fails
