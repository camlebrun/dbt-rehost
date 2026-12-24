## ADDED Requirements

### Requirement: Each dialect describes its own behaviour
The system SHALL hold, for each dialect, the SQL and the behaviour of each abstract function: arguments, result type, NULL handling, and any setting it depends on. Entries SHALL be indexed by abstract function per dialect, never by pair.

#### Scenario: Adding a dialect
- **WHEN** a dialect is added
- **THEN** one file is added for it, and no other dialect's file changes

### Requirement: Every fact carries its evidence
Each function SHALL have, per target, the engine, version and date that executed its cases. SQL without such evidence SHALL NOT be written by the hand-written step.

#### Scenario: Missing evidence
- **WHEN** a dialect has SQL for a function whose cases were never executed on it
- **THEN** the finding stays manual and the report proposes that SQL

### Requirement: The same cases run on every engine
The system SHALL keep one set of cases per abstract function, with inputs, expected value and expected type, and SHALL run it unchanged on each engine. Each set SHALL include NULL and the known differences between dialects.

#### Scenario: A difference is caught
- **WHEN** the SQL for `timestamp_diff` counts 1 hour from 10:59 to 11:01
- **THEN** the case fails, because BigQuery returns 0

### Requirement: Evidence expires
Evidence SHALL no longer count once the SQL of the entry or its cases have changed since the execution.

#### Scenario: Edited SQL
- **WHEN** the SQL of a `run-verified` entry is edited without running its cases again
- **THEN** the entry is no longer `run-verified`, and a test fails

### Requirement: The automatic rate is measured
The system SHALL measure, for each target, the share of a fixed list of common expressions that is rewritten automatically, and list the others with the reason. A test SHALL fail when an expression silently becomes manual or automatic.

#### Scenario: An expression becomes manual
- **WHEN** a change makes `date_trunc(d, month)` manual on Snowflake
- **THEN** a test fails and names it

### Requirement: An emulator is not the warehouse
Evidence from an emulator SHALL have its own tier, `emulator-verified`, below `run-verified`. A name only BigQuery has SHALL NOT be taken as portable because an emulator accepts it.

#### Scenario: BigQuery SQL accepted by the emulator
- **WHEN** the Snowflake emulator runs `unix_millis(t)` unchanged
- **THEN** the function is still reported, and rewritten for Snowflake
