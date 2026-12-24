## MODIFIED Requirements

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
