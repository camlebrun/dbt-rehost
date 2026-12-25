## ADDED Requirements

### Requirement: `sqlglot` is a version that was measured
The package SHALL only accept the minor version of `sqlglot` that the stored results of `conformance/` were made with. Raising it SHALL come with a new run of the campaigns.

#### Scenario: An old version is installed
- **WHEN** `dbt-portable` is installed where `sqlglot` 28.0.0 is
- **THEN** pip replaces it with an accepted version, or refuses the installation

#### Scenario: The limit and the tests disagree
- **WHEN** the version installed in CI isn't one the package accepts
- **THEN** a test fails
