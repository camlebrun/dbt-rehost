## ADDED Requirements

### Requirement: A clean installation is tested
CI SHALL install the built package in an empty environment, with its dependencies, and convert an example project with it.

#### Scenario: A missing file in the package
- **WHEN** the wheel lacks a file the tool reads at run time
- **THEN** CI fails
