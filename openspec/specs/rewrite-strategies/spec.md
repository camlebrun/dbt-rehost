# rewrite-strategies Specification

## Purpose
How a rewrite is chosen and written, for one target or for several, and how drift is caught.
## Requirements
### Requirement: Arbitration order is strict — macro, then sqlglot, then hardcode
For every finding the system attempts to auto-fix, it SHALL attempt resolution in this order and SHALL NOT skip a step for convenience: (1) a native dbt cross-database macro, verified via the compiled output showing which adapter-dispatched implementation was used; (2) a `sqlglot` transpile from the source to the target dialect, verified by compiling and diffing rendered output on both dialects; (3) a manually-authored hardcoded expression, used only when neither of the above succeeds, and only shipped after empirical verification (`dbt show`/`dbt run`) when the concern is a runtime value rather than syntax.

#### Scenario: Native macro available and unambiguous
- **WHEN** a found expression has a dbt cross-database macro with a fixed, unambiguous argument mapping
- **THEN** the system rewrites it using that macro and does not fall back to sqlglot

#### Scenario: Macro exists but argument order is ambiguous across adapters
- **WHEN** a found expression has a matching macro whose argument order/arity is known to vary by adapter
- **THEN** the system reports the finding for manual application and does not auto-rewrite it

#### Scenario: Macro compiles but does the wrong thing
- **WHEN** a macro compiles on a dialect involved in the run but its rendered SQL loses the source's semantics (e.g. `dbt.safe_cast` rendering a plain `cast` on Postgres or ClickHouse)
- **THEN** the system does not use it, and reports the finding unless a later step resolves it

#### Scenario: Translation compiles but is known to change results
- **WHEN** `sqlglot` produces valid SQL known to return different values (e.g. `REGEXP_LIKE` on Snowflake, which must match the whole string)
- **THEN** the system does not use it and reports the finding

#### Scenario: No macro, sqlglot succeeds
- **WHEN** no cross-database macro exists for a found expression, and a Jinja-masked `sqlglot.transpile` produces a compiling, diff-verified equivalent on the target dialect
- **THEN** the system auto-rewrites using the transpiled expression

#### Scenario: Neither macro nor sqlglot suffice
- **WHEN** no macro exists and `sqlglot`'s generator has no correct output for the expression's node shape
- **THEN** the system requires a manually-authored, empirically-verified expression before it can be auto-fixed; absent one, the finding is reported only

### Requirement: `migrate` mode performs a one-way cutover
The system SHALL provide an explicit `migrate` command that rewrites non-portable expressions to target-dialect-only output, with no conditional branch preserving the source dialect's original expression.

#### Scenario: Migrate removes source-dialect branch entirely
- **WHEN** `migrate` is run with a resolved target dialect
- **THEN** the rewritten file contains only the target-dialect-appropriate expression, with no `target.type ==` conditional referencing the original source dialect

### Requirement: `coexist` mode preserves all configured dialects working simultaneously
The system SHALL provide an explicit `coexist` command that rewrites non-portable expressions into a dialect-dispatching conditional (a ternary, or an N-way dispatch for more than two configured dialects) so that every configured dialect continues to produce correct output from the same source file.

#### Scenario: Two-dialect coexistence
- **WHEN** `coexist` is run with source dialect A and target dialect B configured
- **THEN** the rewritten expression evaluates correctly when compiled against both A and B

#### Scenario: Coexist rewrite is idempotent
- **WHEN** `coexist` is run a second time on already-coexist-rewritten output
- **THEN** the file is unchanged (no double-wrapped conditionals)

### Requirement: Rewrite output never hardcodes dialect literals in code, only in configuration-driven templates
The system SHALL parametrize generated conditionals/dispatch logic on the dialects actually configured for the run, and SHALL NOT contain code paths that only work for a specific pair such as `bigquery`/`duckdb`.

#### Scenario: Non-BigQuery pair produces a correct conditional
- **WHEN** `coexist` is run with source dialect `snowflake` and target dialect `trino`
- **THEN** the generated conditional dispatches on `snowflake`/`trino`, with no reference to `bigquery` or `duckdb` in the generated code

### Requirement: `verify` command recompiles and diffs across all configured dialects
The system SHALL provide a `verify` command, CI-usable, that recompiles the project against every configured dialect and exits non-zero if any dialect's compiled output has drifted from the last verified state.

#### Scenario: verify is CI-usable
- **WHEN** `dbt-portable verify` is run in a CI job against all configured dialects
- **THEN** it exits non-zero if any configured dialect's compiled output has drifted from the last verified state, and zero otherwise

### Requirement: `diff --out` persists a Markdown source-vs-fixed diff
The system SHALL provide a `diff --out <file>` command that writes a Markdown source-vs-fixed diff to disk, not only a console-rendered diff.

#### Scenario: diff produces a persisted artifact
- **WHEN** `dbt-portable diff --out report.md` is run
- **THEN** a Markdown file is written containing the source-vs-fixed diff, not only a console-rendered diff

