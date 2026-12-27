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

### Requirement: A report says whether the types were known
When the source isn't BigQuery, the summary of a report SHALL give the number of models whose types are known, and the reason for the others, in Markdown and in JSON.

#### Scenario: Two models aren't built on the source
- **WHEN** the types of 10 models are read and 2 of them don't exist in the database
- **THEN** the summary says 8 of 10, and names the two models with the reason

### Requirement: A manual finding names the difference
When the knowledge base covers the function, a manual finding SHALL say which behaviour differs or which evidence is missing, instead of a general reason.

#### Scenario: Missing execution
- **WHEN** `string_agg` is manual on Snowflake because its cases were never executed there
- **THEN** the report says so, and says that a group with only NULLs is where the dialects differ

### Requirement: A rewrite shows its evidence
For a rewrite covered by the knowledge base, the JSON report SHALL give the engine and version that executed its cases.

#### Scenario: Verified on Postgres
- **WHEN** a rewrite was verified on Postgres
- **THEN** its JSON finding names Postgres and the version

### Requirement: A report leads to the model and the line
The report SHALL list each file with its model name and the lines left to do by hand, and give the share of findings rewritten automatically.

#### Scenario: One line to do by hand
- **WHEN** a finding on line 7 of `fct_orders.sql` is left to a human
- **THEN** the report shows `fct_orders` with line 7, and the JSON has `manual_lines: [7]`

### Requirement: What is left is said on screen
`migrate`, `coexist` and `diff` SHALL end by giving how many lines are left by hand and how many are to check, with
examples as `file:line` and their reason, with or without `--report`.

#### Scenario: Lines left by hand
- **WHEN** `migrate --dry-run` leaves lines by hand
- **THEN** the last lines of the output give their number, some of them, and how to see them all

#### Scenario: Nothing left
- **WHEN** nothing is left by hand nor to check
- **THEN** the command says so

