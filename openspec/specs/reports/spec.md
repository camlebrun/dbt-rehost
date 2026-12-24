# reports Specification

## Purpose
TBD - created by archiving change detailed-reports. Update Purpose after archive.
## Requirements
### Requirement: A report is written as Markdown and as JSON
The system SHALL write the report of a run as a Markdown file and a JSON file holding the same findings. The JSON SHALL carry a `schema_version`. Paths of the project's files SHALL be relative to the project.

#### Scenario: Analyze writes both
- **WHEN** `dbt-portable analyze --out report.md` is run
- **THEN** `report.md` and `report.json` are written, with the same findings

### Requirement: A report separates what was rewritten from what is left to a human
Each finding SHALL give its file, position, rule, dialects, support, confidence and a status: `automatic`, `if_it_compiles` or `manual`. A `manual` finding SHALL give advice and the reason it was not rewritten; any other SHALL give the rewrite.

#### Scenario: A finding left to a human explains itself
- **WHEN** a finding can't be rewritten safely
- **THEN** its status is `manual`, and the report gives the original SQL, the reason and a suggestion

#### Scenario: Analyze doesn't claim an unchecked translation
- **WHEN** `analyze` finds SQL whose translation has not been compiled
- **THEN** its status is `if_it_compiles`, not `automatic`

### Requirement: Rewrites can be reported
`migrate` and `coexist` SHALL accept `--report <file>`, which adds the diff of each file to the report and says whether the files were written.

#### Scenario: Report of a dry run
- **WHEN** `migrate --dry-run --report report.md` is run
- **THEN** the report is written, says that no file was changed, and the project's files are untouched

