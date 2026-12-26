## ADDED Requirements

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
