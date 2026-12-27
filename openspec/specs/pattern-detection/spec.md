# pattern-detection Specification

## Purpose
How SQL and configuration that don't carry over to another dialect are found.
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

### Requirement: A missing incremental strategy is detected
For a target whose adapter appends by default, the system SHALL report an incremental model that has a `unique_key` and no `incremental_strategy`, and SHALL write `merge` for that target. When a YAML file of the project sets a strategy, or when the model isn't known to be incremental, it SHALL only report it.

#### Scenario: Migration to Trino
- **WHEN** a model has `materialized='incremental'` and `unique_key='id'` only
- **THEN** `migrate --target trino` adds `incremental_strategy='merge'`

### Requirement: SQL that can't be rewritten is still reported
The system SHALL report `QUALIFY` and `* except (...)` on the targets that don't have them, SQL held in a Jinja string, and contract types without a reliable equivalent.

#### Scenario: SQL in a Jinja string
- **WHEN** a model contains `{{ my_macro("ifnull(a, b)") }}` and the target is Trino
- **THEN** a manual finding names `ifnull`, and the file is unchanged

### Requirement: Every form of column type is read
Seed types SHALL be rewritten whether `column_types` is written on one line or several, and contract types such as `datetime` or `array<string>` SHALL be translated.

#### Scenario: Types on one line
- **WHEN** a seed has `column_types: {a: string, b: float64}` and the target is DuckDB
- **THEN** both types are translated

### Requirement: An unknown type is never silent
When the type of a column decides whether an expression gives another value on the target without an error, and that type is unknown, the system SHALL report the expression.

#### Scenario: A number of seconds read as a timestamp
- **WHEN** a ClickHouse model contains `toUnixTimestamp64Milli(toDateTime64(a, 3, 'UTC'))` and the type of `a` is unknown
- **THEN** it is reported, as it is when `a` is known to be a number

#### Scenario: The source refuses any other type
- **WHEN** a DuckDB model contains `date_trunc('hour', a)`, which DuckDB refuses on a text, and the type of `a` is unknown
- **THEN** `a` is taken for a date or a timestamp, and the expression is not reported for its type

### Requirement: Jinja inside a Jinja string
The system SHALL read a Jinja block to its real end when a string in it contains `{{ }}`, and SHALL check the rest of the file.

#### Scenario: A post_hook with Jinja
- **WHEN** a model starts with `{{ config(post_hook="delete from {{ this }} where a < '{{ x }}'") }}`
- **THEN** the SQL after it is checked, and the block is written back unchanged

### Requirement: An operator of Postgres the target doesn't run alike is warned
The system SHALL warn about an operator of Postgres that wasn't measured to give the same value on the target, inside a
call or not, unless the expression that holds it was written again from executed evidence.

#### Scenario: A JSON path inside a call
- **WHEN** a model contains `coalesce(payload::json #>> '{device,os}', 'unknown')` and is converted to DuckDB
- **THEN** the line is warned

#### Scenario: An operator both run alike
- **WHEN** a model contains `a @> b` and is converted to DuckDB
- **THEN** nothing is warned

### Requirement: A type that dbt gives is not a finding
A NULL cast to a type written by a `dbt.type_*()` macro SHALL NOT be left to a human, on any target. It SHALL NOT be reported where the target runs it as it is. Where the target refuses it, the system SHALL rewrite it. A column cast to such a type is still checked, because the type may differ: FLOAT has 4 bytes on DuckDB and 8 on Postgres.

#### Scenario: A cast to dbt.type_string()
- **WHEN** a model contains `cast(null as {{ dbt.type_string() }})`
- **THEN** nothing is reported to Postgres, DuckDB, Snowflake, BigQuery or Trino

#### Scenario: ClickHouse, where a type is not Nullable by default
- **WHEN** the same model goes to ClickHouse, which answers "Cannot convert NULL to a non-nullable type"
- **THEN** it becomes `CAST(NULL AS Nullable({{ dbt.type_string() }}))`, without a human

#### Scenario: A column cast to dbt.type_float()
- **WHEN** a DuckDB model contains `cast(a as {{ dbt.type_float() }})` and goes to Postgres
- **THEN** it is reported, with the two sizes, and left as it is

