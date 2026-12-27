## ADDED Requirements

### Requirement: The declared precision of a column is read from its relation
The system SHALL read the columns of the relations a model reads through the adapter, with their precision, without
reading a row. It SHALL use a precision only when the column is certain to come from that relation.

#### Scenario: A declared column
- **WHEN** a model casts to `numeric` a column declared `numeric(12,2)` in the one relation it reads, towards DuckDB
- **THEN** it is written `decimal(12, 2)`

#### Scenario: Two relations with the name
- **WHEN** two of the relations have a column with that name
- **THEN** the precision is unknown, and the line is left by hand

#### Scenario: No precision
- **WHEN** the column is `numeric` without precision, or a text
- **THEN** the line is left by hand
