## ADDED Requirements

### Requirement: The documentation is a site built from the repository's files
The documentation SHALL be served at `https://dbt-rehost.camillelebrun.fr`, its pages written from `README.md` and `docs/`.

#### Scenario: A limit is added
- **WHEN** a change to `docs/limits.md` is merged into `main`
- **THEN** the site shows it, without any other edit
