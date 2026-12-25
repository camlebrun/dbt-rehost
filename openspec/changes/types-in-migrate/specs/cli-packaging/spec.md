## ADDED Requirements

### Requirement: `--no-types` keeps a command offline
`migrate`, `coexist`, `diff` and `analyze` SHALL accept `--no-types`: no connection is opened, and an existing types file is still used.

#### Scenario: A CI without a database
- **WHEN** `analyze --no-types` is run
- **THEN** no connection is opened, and the report says which models have no types
