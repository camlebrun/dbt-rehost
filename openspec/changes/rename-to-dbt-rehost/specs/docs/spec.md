## MODIFIED Requirements

### Requirement: README documents install, quickstart, and command reference for the packaged tool
The system's `README.md` SHALL describe installation, a quickstart, and a command reference for `dbt-rehost` as a general package, not as a coverage inventory of one project's specific findings.

#### Scenario: New user can get started from the README alone
- **WHEN** a user who has never seen this repo reads `README.md`
- **THEN** they can install the package and run a first `analyze`/`migrate`/`coexist` command without reading source code

## ADDED Requirements

### Requirement: The README says first that the SQL is rewritten
The first sentence of `README.md` SHALL say that the tool rewrites a dbt project's SQL for another warehouse.

#### Scenario: A reader opens the repository
- **WHEN** a reader reads the first sentence under the title of `README.md`
- **THEN** it says that the SQL is rewritten
