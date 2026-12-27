## ADDED Requirements

### Requirement: A release is published to PyPI
A release tag in `camlebrun/dbt-rehost` SHALL publish the package to PyPI once CI and the GitHub Release have passed. The source package SHALL hold only the package, `README.md`, `LICENSE`, `pyproject.toml` and what the build tool adds.

#### Scenario: A tag is pushed
- **WHEN** `v1.0.0` is pushed on `main`
- **THEN** `pip install dbt-rehost==1.0.0` installs the tool
