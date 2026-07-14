# cli-packaging Specification

## Purpose
TBD - created by archiving change cli-packaging. Update Purpose after archive.
## Requirements
### Requirement: The tool is installable via pip as `dbt-portable`
The system SHALL be packaged with a `pyproject.toml` exposing a console-script entry point (`dbt-portable`), installable via `pip install dbt-portable` (or `pip install -e .` locally), with `dbt-core` as an optional extra rather than a hard runtime dependency.

#### Scenario: Editable install works end-to-end
- **WHEN** a developer runs `pip install -e .` in the package repo
- **THEN** the `dbt-portable` command becomes available on PATH and `dbt-portable --version` succeeds

#### Scenario: sqlglot-only usage without dbt-core installed
- **WHEN** `dbt-core` is not installed and only detection (no probing) is requested
- **THEN** the relevant commands still function, since sqlglot-based detection does not require `dbt-core`

