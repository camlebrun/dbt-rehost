## MODIFIED Requirements

### Requirement: A report is written as Markdown and as JSON
The system SHALL write the report of a run as a Markdown file and a JSON file holding the same findings. The JSON SHALL carry a `schema_version`. Paths of the project's files SHALL be relative to the project.

#### Scenario: Analyze writes both
- **WHEN** `dbt-rehost analyze --out report.md` is run
- **THEN** `report.md` and `report.json` are written, with the same findings
