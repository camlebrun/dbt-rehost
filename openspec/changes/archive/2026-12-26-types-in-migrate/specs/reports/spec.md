## ADDED Requirements

### Requirement: A report says whether the types were known
When the source isn't BigQuery, the summary of a report SHALL give the number of models whose types are known, and the reason for the others, in Markdown and in JSON.

#### Scenario: Two models aren't built on the source
- **WHEN** the types of 10 models are read and 2 of them don't exist in the database
- **THEN** the summary says 8 of 10, and names the two models with the reason
