## ADDED Requirements

### Requirement: `coexist` accepts `--rewrite-qualify`
`coexist`, and `diff` with `--mode coexist`, SHALL accept `--rewrite-qualify`, off by default. The help SHALL say that it also changes the SQL of the source.

#### Scenario: Off by default
- **WHEN** `coexist --target postgres --dry-run` is run on a model with a `QUALIFY`
- **THEN** the `QUALIFY` is not rewritten, and the finding names `--rewrite-qualify`

#### Scenario: With migrate
- **WHEN** `diff --mode migrate --rewrite-qualify` is run
- **THEN** the command stops with a message saying that `migrate` already rewrites it
