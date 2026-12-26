## ADDED Requirements

### Requirement: The campaigns don't run in UTC
The campaigns SHALL use a session whose time zone isn't UTC on every engine that allows it.

#### Scenario: A rewrite that reads the session
- **WHEN** a rewrite gives BigQuery's value only with a session in UTC
- **THEN** the campaign refuses it
