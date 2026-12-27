## ADDED Requirements

### Requirement: What is left is said on screen
`migrate`, `coexist` and `diff` SHALL end by giving how many lines are left by hand and how many are to check, with
examples as `file:line` and their reason, with or without `--report`.

#### Scenario: Lines left by hand
- **WHEN** `migrate --dry-run` leaves lines by hand
- **THEN** the last lines of the output give their number, some of them, and how to see them all

#### Scenario: Nothing left
- **WHEN** nothing is left by hand nor to check
- **THEN** the command says so
