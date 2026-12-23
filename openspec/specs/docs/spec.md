# docs Specification

## Purpose
TBD - created by archiving change docs-migration. Update Purpose after archive.
## Requirements
### Requirement: README documents install, quickstart, and command reference for the packaged tool
The system's `README.md` SHALL describe installation, a quickstart, and a command reference for `dbt-portable` as a general package, not as a coverage inventory of one project's specific findings.

#### Scenario: New user can get started from the README alone
- **WHEN** a user who has never seen this repo reads `README.md`
- **THEN** they can install the package and run a first `analyze`/`migrate`/`coexist` command without reading source code

### Requirement: Arbitration procedure is publicly documented
The system SHALL document, outside of `design.md`, the macro → sqlglot → hardcode arbitration procedure so package users can understand why a given finding wasn't auto-fixed.

#### Scenario: User looks up why a finding wasn't auto-fixed
- **WHEN** a user encounters a `SUPPORT_MANUAL`/non-auto-fixed finding
- **THEN** the public documentation explains the arbitration order and why manual application was required

