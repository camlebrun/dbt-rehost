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
The system SHALL provide an explicit `migrate` command that rewrites non-portable expressions to target-dialect-only output, with no conditional branch preserving the source dialect's original expression. Where a dbt cross-database macro resolves the expression, the system SHALL write the SQL that macro renders on the target instead of the macro call.

#### Scenario: Migrate removes source-dialect branch entirely
- **WHEN** `migrate` is run with a resolved target dialect
- **THEN** the rewritten file contains only the target-dialect-appropriate expression, with no `target.type ==` conditional referencing the original source dialect

#### Scenario: Migrate writes native SQL rather than a macro
- **WHEN** `migrate` to DuckDB rewrites `safe_cast(quantity as int64)`
- **THEN** the file contains `try_cast(quantity as bigint)`, not a `dbt.safe_cast` call

#### Scenario: The author's Jinja is preserved
- **WHEN** the rewritten expression contains Jinja written by the author, such as `{{ column }}`
- **THEN** that Jinja is still in the native SQL, unchanged

#### Scenario: A macro that can't be rendered safely is kept
- **WHEN** the rendered SQL would be read as Jinja, or lost the author's Jinja
- **THEN** the system writes the macro call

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

### Requirement: `migrate` says whether dbt reads the converted project
After a rewrite with `migrate`, with `--dry-run` or `--yes`, the system SHALL ask dbt to parse the converted project on the target, without a connection. When dbt refuses it, the system SHALL still give its findings and its report, and SHALL show the message of dbt, with the file and the macro it names. This SHALL NOT change the automatic rate or the exit code.

#### Scenario: A macro to complete
- **WHEN** `migrate --target postgres --dry-run --report report.md` runs on a project with a macro that refuses Postgres
- **THEN** the command ends without an error, the report lists the findings of the other files, and its section on dbt names the macro and the model that calls it

#### Scenario: Only the first refusal is known
- **WHEN** dbt refuses the project
- **THEN** the report says that dbt stops at the first error, and that there may be others

#### Scenario: What the migration fixes isn't reported
- **WHEN** a source has the `database` of a BigQuery project, and the target is ClickHouse
- **THEN** the report says that dbt reads the converted project

#### Scenario: The project is ready
- **WHEN** dbt parses the converted project without an error
- **THEN** the report says so in one line

### Requirement: The `database` of a source is accepted by every target
When it converts a source that has a `database`, the system SHALL write a value that dbt accepts on the target, including ClickHouse, whose profile has no `database`. It is a hand-written rewrite, step 3 of the arbitration, `compile-verified`.

#### Scenario: To ClickHouse
- **WHEN** a source has `database: my-project` and the project is migrated to ClickHouse
- **THEN** dbt parses the project, and `source()` gives the schema and the table

#### Scenario: Already conditional
- **WHEN** a source has `database: "{{ 'my-project' if target.type == 'bigquery' else target.database }}"`, as this tool wrote it before
- **THEN** it is made acceptable to ClickHouse too

### Requirement: QUALIFY becomes a subquery
With `migrate`, when the target has no `QUALIFY`, the system SHALL write a subquery that computes the condition and an outer query that filters on it, and SHALL keep the rest of the text of the model. This is a hand-written rewrite, step 3 of the arbitration. It SHALL only be written for a source and a target where its cases were executed with the same rows, and SHALL carry the confidence of that execution: run-verified, or emulator-verified for Snowflake.

#### Scenario: The latest row of each group
- **WHEN** a model written for DuckDB ends with `select a, b from t where b > 5 qualify row_number() over (partition by a order by b desc) = 1` and the target is Postgres
- **THEN** the result has the same rows and exactly the columns `a` and `b`

#### Scenario: A condition on an alias
- **WHEN** a model contains `select a, row_number() over (partition by a order by b) as n from t qualify n <= 2`
- **THEN** the outer query filters on `n <= 2`, and `n` stays in the result
- **AND** from DuckDB or Snowflake, the report says to check that the table has no column `n`

#### Scenario: Jinja and comments
- **WHEN** the `from` is a `{{ ref('x') }}`, the `where` is in `{% if is_incremental() %}` and the columns have comments
- **THEN** they are written back unchanged

#### Scenario: A target that has QUALIFY
- **WHEN** the target is ClickHouse, DuckDB or Snowflake
- **THEN** the `QUALIFY` is left as it is

#### Scenario: A source that was never executed
- **WHEN** the cases were not executed for the source
- **THEN** the `QUALIFY` is reported, not rewritten

### Requirement: A QUALIFY that can't be proven is reported
The system SHALL report a `QUALIFY`, with its reason, and SHALL NOT rewrite it, when the subquery could return other rows or other columns: `select *`, a column without a name or a name given twice, `distinct`, `order by` or `limit` after it, a name of the condition that is also the alias of another expression, or Jinja that decides the columns. With `coexist` it SHALL always be reported.

#### Scenario: A limit after the filter
- **WHEN** a model contains `select a from t qualify row_number() over (partition by a order by b) = 1 order by a limit 2`
- **THEN** it is reported, because the limit applies to the rows that are kept

#### Scenario: Every column
- **WHEN** a model contains `select * from t qualify row_number() over (partition by a order by b) = 1`
- **THEN** it is reported, and the advice is to list the columns

#### Scenario: An alias that hides a column
- **WHEN** a model contains `select -a as a from t qualify row_number() over (order by a) = 1`
- **THEN** it is reported, because `a` isn't the same thing on every source

### Requirement: Rows that nothing tells apart are said
When every key of the `order by` of the window is also in its `partition by`, or when it has no `order by`, the system SHALL rewrite the `QUALIFY` and the report SHALL say that the source may keep any of these rows.

#### Scenario: Ordered by a key of the group
- **WHEN** a model contains `qualify row_number() over (partition by station_id, day order by day desc) = 1`
- **THEN** it is rewritten, and listed in "Rewritten, but to check"

