# pattern-detection Specification

## Purpose
TBD - created by archiving change pattern-detection. Update Purpose after archive.
## Requirements
### Requirement: Detection is dialect-aware via a shared SQL AST, not source-dialect-specific regex
The system SHALL detect non-portable SQL expressions by parsing them with `sqlglot` against the configured source dialect, not by matching text patterns written against one specific dialect's lexical quirks.

#### Scenario: Non-BigQuery source is scannable
- **WHEN** `analyze` is run with `--dialect-input snowflake` against Snowflake-flavored SQL
- **THEN** the system detects Snowflake-specific non-portable constructs, not only BigQuery ones

#### Scenario: Any supported pair can be analyzed
- **WHEN** `analyze` is run for any source/target pair among BigQuery, Snowflake, Trino, DuckDB, Postgres and ClickHouse
- **THEN** it completes, and only suggests a rewrite written for that pair or resolved for it

#### Scenario: A lenient target parser is not taken as proof
- **WHEN** `sqlglot` can parse an expression in the target dialect but renames one of its functions or types there (e.g. `SAFE_CAST` to `TRY_CAST` on DuckDB)
- **THEN** the expression is still reported

#### Scenario: Detection and rewrite strategy are independent
- **WHEN** the same non-portable expression is found
- **THEN** the detection result (the `Finding`) does not itself encode whether the eventual fix will be `migrate` or `coexist` — that decision belongs to `rewrite-strategies`

### Requirement: Jinja blocks are masked before any sqlglot parse or transpile
The system SHALL mask every Jinja `{{ ... }}` and `{% ... %}` block with a placeholder bare identifier before passing SQL text to `sqlglot`, and SHALL restore the original Jinja text afterward.

#### Scenario: Jinja-templated argument is preserved
- **WHEN** a SQL expression contains a Jinja block, e.g. `REGEXP_CONTAINS(upper({{ column_name }}), r'...')`
- **THEN** the transpiled output preserves `{{ column_name }}` verbatim and does not misinterpret the braces as SQL/JSON syntax

### Requirement: Findings carry an explicit confidence tier
Every `Finding` produced by detection SHALL carry a `confidence` value of exactly one of: `run-verified`, `compile-verified`, `sqlglot-unverified`. This is distinct from whether the finding is auto-fixable.

#### Scenario: Compile-only dialect pair is labeled accordingly
- **WHEN** a finding's correctness for the resolved target dialect has only been confirmed via `dbt compile`, not real execution
- **THEN** its `confidence` is `compile-verified`, never silently reported as equivalent to a `run-verified` finding

### Requirement: Detection flags non-portable incremental materialization configuration
The system SHALL scan model configuration (`materialized: incremental`, `incremental_strategy: ...`) and emit a warning-level finding when the configured strategy is not guaranteed portable across the dialects currently configured, distinct from SQL/YAML syntax findings.

#### Scenario: Merge strategy flagged for a non-merge-capable target
- **WHEN** a model configures `incremental_strategy: merge` and the configured target dialect's adapter does not support `merge`
- **THEN** `analyze` emits a distinct warning finding for that model, separate from any cast/function findings

#### Scenario: No incremental models present
- **WHEN** the scanned project has no incremental models
- **THEN** no incremental-strategy findings are produced

### Requirement: Idempotent detection
The system SHALL NOT re-report an already-fixed occurrence as a new, unresolved finding.

#### Scenario: Re-running analyze after fix
- **WHEN** `analyze` is run immediately after `fix`/`migrate`/`coexist` has rewritten a file
- **THEN** the previously-fixed occurrence does not appear as an unresolved finding

