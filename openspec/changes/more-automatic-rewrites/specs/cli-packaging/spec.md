## ADDED Requirements

### Requirement: A command can be limited to one model
The CLI SHALL accept `--model NAME`, repeatable, and only read and write the files of these models.

#### Scenario: One model
- **WHEN** `migrate --target snowflake --yes --model fct_orders` is run
- **THEN** no other model is changed

#### Scenario: Unknown name
- **WHEN** no model has that name
- **THEN** the command fails and gives close names
