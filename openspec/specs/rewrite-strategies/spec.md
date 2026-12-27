# rewrite-strategies Specification

## Purpose
How a rewrite is chosen and written, for one target or for several, and how drift is caught.
## Requirements
### Requirement: Arbitration order is strict — macro, then sqlglot, then hardcode
For every finding the system attempts to auto-fix, it SHALL attempt resolution in this order and SHALL NOT skip a step for convenience: (1) a native dbt cross-database macro, verified via the compiled output showing which adapter-dispatched implementation was used; (2) a `sqlglot` transpile from the source to the target dialect, verified by compiling and diffing rendered output on both dialects and, when the source is BigQuery, by an execution on the target; (3) a manually-authored hardcoded expression, used only when neither of the above succeeds, and only shipped after empirical verification (`dbt show`/`dbt run`) when the concern is a runtime value rather than syntax.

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
- **WHEN** no cross-database macro exists for a found expression, and a Jinja-masked `sqlglot.transpile` produces a compiling, diff-verified equivalent on the target dialect, whose cases were executed there when the source is BigQuery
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
The system SHALL report a `QUALIFY`, with its reason, and SHALL NOT rewrite it, when the subquery could return other rows or other columns: `select *`, a column without a name or a name given twice, `distinct`, `order by` or `limit` after it, a name of the condition that is also the alias of another expression, or Jinja that decides the columns. With `coexist` it SHALL also be reported for a name that needs quotes when the dialects of the run don't write them the same way, and it SHALL be reported unless `--rewrite-qualify` is given.

#### Scenario: A limit after the filter
- **WHEN** a model contains `select a from t qualify row_number() over (partition by a order by b) = 1 order by a limit 2`
- **THEN** it is reported, because the limit applies to the rows that are kept

#### Scenario: Every column
- **WHEN** a model contains `select * from t qualify row_number() over (partition by a order by b) = 1`
- **THEN** it is reported, and the advice is to list the columns

#### Scenario: An alias that hides a column
- **WHEN** a model contains `select -a as a from t qualify row_number() over (order by a) = 1`
- **THEN** it is reported, because `a` isn't the same thing on every source

#### Scenario: A name in quotes
- **WHEN** a model written for BigQuery contains ``select id as `my col` from t qualify row_number() over (partition by g order by id) = 1`` and is converted with `coexist --rewrite-qualify --target postgres`
- **THEN** it is reported, and the advice is to give a plain alias

#### Scenario: Quotes that aren't needed
- **WHEN** the same model is written with `` `Total` `` and converted with `migrate` or `coexist --rewrite-qualify`
- **THEN** the inner and the outer query both write `Total` without quotes

### Requirement: Rows that nothing tells apart are said
When every key of the `order by` of the window is also in its `partition by`, or when it has no `order by`, the system SHALL rewrite the `QUALIFY` and the report SHALL say that the source may keep any of these rows.

#### Scenario: Ordered by a key of the group
- **WHEN** a model contains `qualify row_number() over (partition by station_id, day order by day desc) = 1`
- **THEN** it is rewritten, and listed in "Rewritten, but to check"

### Requirement: A function never executed from BigQuery is reported
When the source is BigQuery, the system SHALL report a function, or a shape of its arguments, that has no execution on the target, whether its SQL reads the same there or sqlglot translates it. The finding SHALL be manual, SHALL name the source and the target, and SHALL propose sqlglot's translation when there is one. The lookup SHALL be indexed by abstract function per dialect, never by pair. SQL from a strategy registered by the user SHALL still be written.

#### Scenario: It reads the same and was never executed
- **WHEN** a model contains a function that no case has, and the target reads the same text
- **THEN** the report has a manual finding `never executed from bigquery to <target>`, and the SQL is unchanged

#### Scenario: Only sqlglot translates it
- **WHEN** a model contains `format_date('%U', d)` and the target is Postgres
- **THEN** the finding is manual, the SQL is unchanged, and the translation is only proposed

#### Scenario: The share says it
- **WHEN** the only finding of a project is a function that was never executed
- **THEN** the share of SQL expressions with nothing to do by hand is under 100 %

### Requirement: The week of a date counts from Sunday
From BigQuery, `extract(week from d)` SHALL return BigQuery's number on the target: weeks start on Sunday, and the days before the first Sunday are in week 0. It SHALL be written by the hand-written step with the tier `run-verified` (`emulator-verified` on an emulator), or reported.

#### Scenario: A Monday in the second week
- **WHEN** `extract(week from date '2024-01-08')` is converted to DuckDB, Postgres or Trino
- **THEN** it returns 1, not 2, or the finding is manual

#### Scenario: Before the first Sunday
- **WHEN** `extract(week from date '2024-01-06')` is converted
- **THEN** it returns 0, or the finding is manual

### Requirement: A NULL argument makes `greatest` and `least` NULL
From BigQuery, `greatest` and `least` SHALL return NULL as soon as one argument is NULL, on every target. Where the engine ignores NULL, the hand-written step SHALL write the test, with the tier `run-verified`.

#### Scenario: One NULL on Postgres
- **WHEN** `greatest(a, b)` is converted to Postgres and `b` is NULL
- **THEN** the result is NULL

### Requirement: `substr` from position 0 starts at the first character
From BigQuery, a start written `0` SHALL give the same text as a start of 1. It SHALL be written by the hand-written step with the tier `run-verified`, or reported. A start that is computed SHALL be reported unless its cases, 0 included, were executed.

#### Scenario: Position 0
- **WHEN** `substr('hello', 0, 2)` is converted to any target
- **THEN** it returns `he`, or the finding is manual

### Requirement: A search in an array is rewritten or reported
From BigQuery, `x in unnest([a, b])` SHALL be written `x in (a, b)` by the hand-written step, with the tier `run-verified`, when the list is written in the SQL. In any other case, on a target that refuses it, it SHALL be reported.

#### Scenario: A list
- **WHEN** `status in unnest(['paid', 'sent'])` is converted to Postgres
- **THEN** it becomes `status in ('paid', 'sent')`

#### Scenario: An array column
- **WHEN** `x in unnest(tags)` is converted to Postgres
- **THEN** the finding is manual

### Requirement: A window without a frame is reported for Snowflake
When Snowflake is the source or the target, `last_value`, `nth_value`, and `first_value` that skips NULL, over a window with an order and no frame, SHALL be reported as manual: Snowflake reads the whole group, the others stop at the current row.

#### Scenario: No frame
- **WHEN** `last_value(a) over (order by b)` is converted to Snowflake
- **THEN** the finding is manual and says to write the frame

### Requirement: A NULL is a value for `first_value` and `last_value`
From BigQuery to ClickHouse, `first_value` and `last_value` SHALL be written, by the hand-written step with the tier `run-verified`, with the functions that keep NULL. From ClickHouse, they SHALL be written with `ignore nulls`, or reported.

#### Scenario: The last value is NULL
- **WHEN** the last row of a group is NULL and the target is ClickHouse
- **THEN** `last_value` returns NULL

### Requirement: `regexp_replace` replaces as many matches as the source
From DuckDB and Postgres, `regexp_replace` SHALL replace the first match without the flag `g`, and all of them with it, on every target. It SHALL be written by the hand-written step where it was executed, and reported elsewhere, as well as with any other flag.

#### Scenario: The first match on ClickHouse
- **WHEN** `regexp_replace(a, 'x', 'y')` is converted from DuckDB to ClickHouse
- **THEN** it becomes `replaceRegexpOne(a, 'x', 'y')`

#### Scenario: The first match on Trino
- **WHEN** `regexp_replace(a, 'x', 'y')` is converted from Postgres to Trino
- **THEN** the finding is manual, and says that Trino replaces every match

### Requirement: Nothing right means reported
When every step of a function returned another value or was refused on the target, the system SHALL report it even if the target reads the same text.

#### Scenario: An array column on ClickHouse
- **WHEN** `from unnest(tags) as x` is converted to ClickHouse
- **THEN** the finding is manual

### Requirement: The types of a seed are the ones of the target
The system SHALL convert a type written in the `column_types` of a seed when the target doesn't have this word, even if a cast gives the same type everywhere. Types SHALL be indexed by abstract type per dialect, never by pair. This is a hand-written rewrite, step 3 of the arbitration, run-verified on DuckDB, Postgres, Trino and ClickHouse, and emulator-verified on Snowflake.

#### Scenario: A key of BigQuery
- **WHEN** a seed has `column_types: {id: int64}` and the project is converted for Postgres
- **THEN** the type is `bigint`, and `dbt seed` creates the table

### Requirement: A second project is compared table by table
`examples/retail` SHALL be converted, built twice on each engine and compared with BigQuery. A table that isn't built SHALL be counted as left by hand only when the report names its model or one that it reads.

#### Scenario: Nothing was reported
- **WHEN** a model is refused by the target and neither it nor what it reads has a line left by hand
- **THEN** the campaign fails and names the model

### Requirement: A division by a window keeps its decimals
The system SHALL convert `a / f(b) over (...)` as any other division, with the step of the arbitration proven for a division on this dialect, run-verified, and emulator-verified on Snowflake.

#### Scenario: The share of a total
- **WHEN** `n / sum(n) over ()` is converted for Postgres, and `n` is an integer
- **THEN** the result has decimals, as on BigQuery

### Requirement: A calendar is written on every target
`from unnest(generate_date_array(a, b)) as day`, by a number of days or weeks, SHALL be written by hand for each dialect, step 3 of the arbitration, run-verified, and emulator-verified on Snowflake. By month, or with a column in its bounds on ClickHouse and Snowflake, it SHALL be reported.

#### Scenario: Every day of a month
- **WHEN** a model reads `unnest(generate_date_array(date '2024-02-27', date '2024-03-02')) as day` and is converted for Postgres
- **THEN** it gives 5 days, February 29 included

### Requirement: A partition of BigQuery doesn't stop DuckDB
When the target is DuckDB, `migrate` SHALL remove `partition_by` when it is a dictionary, and `coexist` SHALL keep it for the source only. It changes how the table is stored, none of its rows. This is a hand-written rewrite, step 3 of the arbitration, run-verified on DuckDB. In a `.yml` file, it SHALL be reported.

#### Scenario: A table partitioned by month
- **WHEN** a model has `config(partition_by={'field': 'day', 'data_type': 'date', 'granularity': 'month'})` and is converted for DuckDB
- **THEN** the model is built, with the same rows as on BigQuery

### Requirement: No row before gives NULL
`lag` and `lead` without a default SHALL give NULL when there is no such row, whatever the column is. This is step 3 of the arbitration on ClickHouse, run-verified.

#### Scenario: The first row on ClickHouse
- **WHEN** `lag(id) over (order by id)` is converted for ClickHouse and `id` isn't Nullable
- **THEN** the first row gives NULL, not 0

### Requirement: An alias never hides a column on ClickHouse
When a SELECT gives an expression the name of a column that it reads elsewhere, the system SHALL write this column with its table for ClickHouse, step 3 of the arbitration, run-verified. When the FROM holds several tables, it SHALL be reported.

#### Scenario: A column read after its alias
- **WHEN** `select n + 1 as n, n * 10 as m from t` is converted for ClickHouse
- **THEN** `m` is computed from the column, as on BigQuery

### Requirement: Dates before 1970 are kept on ClickHouse
Types SHALL be indexed by abstract type per dialect, never by pair, and a date or a timestamp SHALL be written with a type that holds the years 1900 to 2299. This is step 3 of the arbitration, run-verified.

#### Scenario: A date of birth
- **WHEN** `date_trunc(cast('1967-03-15' as date), month)` is converted for ClickHouse
- **THEN** the result is 1967-03-01

### Requirement: What ClickHouse refuses in a join is reported
An outer join whose condition compares two tables with anything but an equality SHALL be reported for ClickHouse, run-verified.

#### Scenario: The last rate before a day
- **WHEN** a model has `left join rates on a.currency = rates.currency and rates.valid_from <= a.day`
- **THEN** it is reported, and the advice names `asof left join`

### Requirement: An exact function is never written as an approximate one
When a source writes an approximate function of another warehouse with its exact function, the reverse reading SHALL NOT be
used: the exact function SHALL stay exact on every target.

#### Scenario: A distinct count from Postgres
- **WHEN** `count(distinct customer_id)` is converted from Postgres to any target
- **THEN** the written SQL counts exactly

### Requirement: BigQuery is a proven target
A rewrite toward BigQuery SHALL only be written when BigQuery returned the source's values for it. An `order by` without a
place for NULLs SHALL keep them at the end where the source has them.

#### Scenario: A window from DuckDB
- **WHEN** `row_number() over (order by n)` is converted from DuckDB to BigQuery
- **THEN** it is written `row_number() over (order by n is null, n)`

### Requirement: The types are read by the command that needs them
When the source isn't BigQuery, `migrate`, `coexist`, `diff` and `analyze` SHALL read in the source database the types of the models that have none, or whose file or macros changed since. No row SHALL be read. Types SHALL be indexed by abstract type per dialect, never by pair, and SHALL only choose between rewrites already proven: the arbitration step and the confidence tier don't change.

#### Scenario: A first migration
- **WHEN** `migrate --dialect-input postgres --target clickhouse --yes` is run on a project built on Postgres, without a types file
- **THEN** the types are read first, and the SQL is the same as after `dbt-portable types`

#### Scenario: Types already known
- **WHEN** every model has types and none changed
- **THEN** no connection is opened

#### Scenario: From BigQuery
- **WHEN** the source is BigQuery
- **THEN** no connection is opened for the types

### Requirement: Missing types never stop a migration
When the types can't be read, the command SHALL go on, SHALL leave by hand what depends on them, and SHALL say for how many models and why. It SHALL stop waiting for the database after a limit.

#### Scenario: The database is stopped
- **WHEN** `migrate` is run and the source database doesn't answer
- **THEN** the project is converted, the screen says that the types are unknown and how to read them, and the exit code is the one of a success

### Requirement: A dry run doesn't touch the project to read the types
With `--dry-run`, and for `diff` and `analyze`, the types SHALL be used without writing the types file or a temporary model in the project.

#### Scenario: A dry run on a clean repository
- **WHEN** `migrate --dry-run` reads the types of a project
- **THEN** no file of the project is created, changed or removed

### Requirement: A failed case blocks an automatic rewrite
When an abstract function has cases executed on the target, the system SHALL write SQL from an arbitration step (dbt macro, sqlglot or hand-written) only if that SQL passes them, with the tier `run-verified`, or `emulator-verified` on an emulator. When a step fails, the next SHALL be tried. This lookup SHALL be indexed by abstract function per dialect, never by pair.

#### Scenario: sqlglot returns another value
- **WHEN** sqlglot's SQL for `to_hex` fails its cases on the target and the hand-written SQL passes them
- **THEN** the hand-written SQL is written, with the tier `run-verified`

#### Scenario: No step passes
- **WHEN** every step fails its cases
- **THEN** the original SQL is unchanged and the finding is manual

### Requirement: No option forces an unproven rewrite
The system SHALL NOT offer an option that writes hand-written SQL whose cases were not executed on the target. That SQL, at the hand-written step and below `run-verified`, SHALL only be proposed in the report.

#### Scenario: Never executed on Snowflake
- **WHEN** the entry for `regex_contains` has no execution on Snowflake
- **THEN** the finding is manual and the report proposes the SQL

### Requirement: SQL that reads the same is checked too
Where execution showed that the same text returns another value on the target, the system SHALL report it and rewrite it: a division of integers, or a condition used as a column.

#### Scenario: Division of integers on Trino
- **WHEN** a model contains `a / b` and the target is Trino
- **THEN** `a` is cast to a DOUBLE

### Requirement: A float keeps its precision
`float64` SHALL NOT become a bare `decimal` on a dialect whose default scale drops decimals: Snowflake, Trino, ClickHouse and DuckDB.

#### Scenario: A latitude on DuckDB
- **WHEN** `cast(latitude as float64)` and its contract are migrated to DuckDB
- **THEN** both are written as DOUBLE, and 43.3055 is not rounded

### Requirement: SQL written by hand is only written where it was executed
When a function's value differs between the source and the target, the system SHALL write its own SQL only for a target where that SQL was executed. For any other target it SHALL leave the finding to a human and propose that SQL.

#### Scenario: Whole hours on DuckDB
- **WHEN** `migrate` to DuckDB rewrites `timestamp_diff(a, b, hour)`
- **THEN** the file contains `DATE_SUB('HOUR', b, a)`, which counts whole hours like BigQuery

#### Scenario: Proposed on Snowflake
- **WHEN** `migrate` to Snowflake finds `regexp_contains(a, r'x')`
- **THEN** the file is unchanged there, and the report proposes `(REGEXP_INSTR(a, 'x') > 0)`

### Requirement: `migrate` suggests native SQL
In `migrate`, the suggestion of a finding left to a human SHALL NOT be a dbt macro.

#### Scenario: No macro signature
- **WHEN** `migrate` leaves a `string_agg` to a human
- **THEN** the suggestion is SQL of the target, with the columns of the original expression

### Requirement: Functions only the source has are reported
The system SHALL report a BigQuery function the target doesn't have, even if sqlglot reads it the same on both.

#### Scenario: farm_fingerprint
- **WHEN** the target is Snowflake and a model calls `farm_fingerprint(a)`
- **THEN** it is reported as manual

### Requirement: `coexist` can write QUALIFY for every dialect
With `coexist --rewrite-qualify`, when a target has no `QUALIFY`, the system SHALL write the subquery of `migrate` once, for the source and every target. This is a hand-written rewrite, step 3 of the arbitration. It SHALL only be written when the cases were executed with the same rows on the source and on every target of the run, and SHALL carry the lowest confidence among them: run-verified, or emulator-verified when Snowflake is one of them.

#### Scenario: One text for all
- **WHEN** a model written for DuckDB with a `QUALIFY` is converted with `coexist --rewrite-qualify --target postgres --target trino`
- **THEN** the file holds one `SELECT` without `QUALIFY` and without a condition on `target.type` around it
- **AND** it gives the same rows on DuckDB, Postgres and Trino

#### Scenario: A dialect that was never executed
- **WHEN** the cases were not executed on one dialect of the run, the source included
- **THEN** the `QUALIFY` is reported, and the report names this dialect

#### Scenario: The source could answer differently
- **WHEN** a model written for DuckDB or Snowflake contains `select a, row_number() over (partition by a order by b) as n from t qualify n = 1`
- **THEN** it is reported, because the source filters on a column `n` if the table has one

#### Scenario: Every target has QUALIFY
- **WHEN** the source is BigQuery and the targets are DuckDB and ClickHouse
- **THEN** the `QUALIFY` is left as it is

#### Scenario: A second run
- **WHEN** `coexist --rewrite-qualify` is run again on its own output
- **THEN** the file is unchanged

### Requirement: No silent wrong value from any source
From every source to every target, a conversion whose execution returned another value than the source SHALL be reported, and SHALL NOT be written. A test SHALL count these cases for each pair and fail above 0.

#### Scenario: Division from DuckDB to Trino
- **WHEN** a DuckDB model contains `a / b`, which reads the same on Trino
- **THEN** a finding is reported, because Trino drops the decimals of integers

#### Scenario: A test as a column on ClickHouse
- **WHEN** a ClickHouse model selects `startsWith(s, 'H')`, which is 0 or 1 there
- **THEN** it becomes a number on the target, and stays a condition in a WHERE

#### Scenario: Only the emulator says so
- **WHEN** a Trino model contains `d + interval '1' day`, goes to Snowflake, and the type of `d` is unknown
- **THEN** it is reported, because the emulator gives a TIMESTAMP and no real account was used

#### Scenario: Bytes instead of characters
- **WHEN** a Postgres model contains `upper(s)` and goes to ClickHouse
- **THEN** it is written `upperUTF8(s)`, or reported

### Requirement: A function never executed is reported
Between two dialects whose pair was measured, a function that no case executed with the right value SHALL be reported with that reason, and SHALL NOT be written. A pair that was never measured SHALL be left as it was.

#### Scenario: No case has this function
- **WHEN** a DuckDB model contains `atan2(a, b)`, goes to Postgres, and no case has it
- **THEN** it is left as it is, and the report says `never executed from duckdb to postgres`

### Requirement: The rate is published per source and target
The system SHALL publish, for each executed pair, the share of cases that are right without hand work, manual, refused by the engine, or wrong.

#### Scenario: Reading the README
- **WHEN** a user wants to go from ClickHouse to Snowflake
- **THEN** the README gives the measured rate for that pair, not BigQuery's

#### Scenario: A name that takes a DATE or a TIMESTAMP
- **WHEN** a Trino model contains `date_trunc('month', d)` and goes to DuckDB
- **THEN** it is reported, because DuckDB returns a TIMESTAMP for a DATE

### Requirement: 95 % per source and target
With the types of the columns known, at least 95 % of the cases SHALL be right without hand work, for each source and target and for each of the two sets: the SQL this tool writes, and the SQL people write. A test SHALL fail below. The rate without types SHALL be published and SHALL NOT have a floor. No wrong value SHALL be accepted to raise a rate.

#### Scenario: One set is under the floor
- **WHEN** ClickHouse to Snowflake is at 97 % on the SQL this tool writes and at 88 % on the SQL people write
- **THEN** the pair is under the floor

### Requirement: Two executed halves make a rewrite
When an expression has the shape of SQL executed on the source for a case, the system SHALL write the SQL executed on the target for the same case, with the arguments of the expression. When the meaning depends on the type of an argument, that type SHALL be known.

#### Scenario: From Trino to Postgres
- **WHEN** a Trino model contains `date_trunc('month', created)` and `created` is a DATE
- **THEN** Postgres gets `CAST(DATE_TRUNC('MONTH', created) AS DATE)`

#### Scenario: The type is unknown
- **WHEN** nothing says whether `created` is a DATE or a TIMESTAMP
- **THEN** it is reported

### Requirement: Types come from dbt's catalog
When `target/catalog.json` exists, the system SHALL read the types of the columns in it. A name with two different types in the catalog, or given again by an alias in the file, SHALL be unknown.

#### Scenario: The same name, two types
- **WHEN** `created` is a DATE in one table and a TIMESTAMP in another
- **THEN** its type is unknown and nothing is written from it

### Requirement: The order of NULLs is kept
In a window, and in a query with a LIMIT, the system SHALL write `nulls first` or `nulls last` when the source and the target don't put NULLs at the same end.

#### Scenario: A window from BigQuery to Trino
- **WHEN** a model contains `row_number() over (order by n)`
- **THEN** it becomes `row_number() over (order by n nulls first)`

### Requirement: Types are read in the source database
The system SHALL provide a command that reads, in the source database, the types of the inputs, the CTEs and the result of each model, and stores them per model. It SHALL NOT read rows.

#### Scenario: A column made in a CTE
- **WHEN** a CTE contains `cast(raw_date as date) as d` and the model selects `date_trunc('month', d)`
- **THEN** `d` is known as a date, and the expression is rewritten without a human

#### Scenario: The same name in two models
- **WHEN** `station_id` is a text in one model and an integer in another
- **THEN** each model uses its own type

#### Scenario: The same name with two types in one model
- **WHEN** a model reads `station_id` as a text and gives it back as an integer
- **THEN** its type is unknown in that model

#### Scenario: A model changed since
- **WHEN** the compiled SQL of a model isn't the one that was described
- **THEN** its stored types are not used, and the report says so

### Requirement: The letters of a date format are a text
The system SHALL write the letters of a date format that aren't a directive as a text on every target, never as a pattern. This is step 2 of the arbitration, or step 3 on Snowflake, run-verified, and emulator-verified on Snowflake. Evidence SHALL be per function per dialect, never by pair, and a format with letters SHALL need its own.

#### Scenario: An ISO timestamp
- **WHEN** `parse_timestamp('%Y-%m-%dT%H:%M:%SZ', x)` is converted for Postgres and `x` is `2023-09-11T05:44:10Z`
- **THEN** the result is 05:44:10

### Requirement: A result doesn't depend on the time zone of the session
A rewrite SHALL return the same value whatever the time zone of the session is. When the SQL of the source itself reads the session, it SHALL be reported. This is step 3 of the arbitration, run-verified.

#### Scenario: An epoch on Trino
- **WHEN** `unix_seconds(t)` is converted for Trino and run with a session in Paris
- **THEN** it returns the epoch of `t` read in UTC

### Requirement: A NUMERIC keeps its decimals
`cast(x as numeric)` SHALL keep at least 6 decimals on every target. The type is indexed by abstract type per dialect, never by pair. This is step 3 of the arbitration on ClickHouse, run-verified.

#### Scenario: A price on ClickHouse
- **WHEN** `cast('74.23' as numeric)` is converted for ClickHouse
- **THEN** the result is 74.23

### Requirement: A rounded division is said
From BigQuery, when `round` holds a division or an average, the report SHALL say that a value exactly halfway can be rounded to the other side, whatever step of the arbitration wrote it, and SHALL keep the confidence of that step.

#### Scenario: A discount
- **WHEN** a model contains `round(amount * (1 - percent / 100), 2)`
- **THEN** it is listed in "Rewritten, but to check"

### Requirement: A decimal division that is cut is said between engines that divide differently
The report SHALL say that `round`, `floor`, `ceil` or a cast to integer over a division or an average that may be of
decimals can give another value, when source and target differ and one of them isn't BigQuery, Postgres or Trino. It
SHALL keep what was written and its confidence: it is run-verified behaviour, not an automatic fix.

#### Scenario: From DuckDB
- **WHEN** a model contains `ceil(amount / 0.7)` and is converted from DuckDB to Postgres
- **THEN** it is listed in "Rewritten, but to check"

#### Scenario: Between exact engines
- **WHEN** the same model is converted from Postgres to Trino
- **THEN** this requirement says nothing

#### Scenario: Floats
- **WHEN** a side of the division is floating point on the source
- **THEN** this requirement says nothing

### Requirement: A truncated decimal division is said for ClickHouse
The report SHALL say that ClickHouse drops decimals of a decimal division, when it is the source or the target. It SHALL
keep what was written: it is run-verified behaviour, not an automatic fix.

#### Scenario: A third
- **WHEN** a model contains `amount / 3` with a decimal `amount` and is converted from Postgres to ClickHouse
- **THEN** it is listed to check

### Requirement: An average of decimals is said for Trino
The report SHALL say that Trino rounds the average of a decimal to the decimals of the column, when it is the source or
the target, run-verified.

#### Scenario: An average price
- **WHEN** a model contains `avg(price)` with a decimal `price` and is converted to Trino
- **THEN** it is listed to check

### Requirement: 95 % on a real project
On `examples/fuel`, written in BigQuery with the shapes of a real project and converted with `migrate`, at least 95 % of the SQL expressions SHALL need nothing by hand, for each of the five other dialects. With `coexist` the rate MAY be lower, but a value SHALL NOT be wrong in either mode. A test SHALL fail below. The README SHALL give this rate next to the rates on the cases, and SHALL list apart what isn't an expression: SQL in Jinja strings, incremental strategies, files that can't be read.

#### Scenario: A target is under the floor
- **WHEN** 8 of 112 expressions are left to a human on Trino with `migrate`
- **THEN** the test fails, because the rate is 92.9 %

#### Scenario: Coexist is under the floor
- **WHEN** the same project has a rate of 90 % with `coexist`
- **THEN** the test passes, and what is left is reported

#### Scenario: A finding disappears
- **WHEN** an expression is no longer reported
- **THEN** it was executed on that target with the right value, or dbt itself writes it

### Requirement: The directions towards BigQuery are executed
The system SHALL execute on BigQuery the SQL converted from each of the five other dialects, and SHALL report the functions that were never executed there.

#### Scenario: A function without a case
- **WHEN** a DuckDB model goes to BigQuery with a function that no case has
- **THEN** it is reported as never executed

### Requirement: The promise of 95 % only covers what is proven
The promise covers `migrate` only. The README SHALL list the directions it covers, and say for each whether it is proven on the cases and the reference project (from BigQuery) or on the cases only (the others). A test SHALL fail when a listed direction is under 95 % on what proves it. A direction towards BigQuery SHALL NOT be listed before its cases were executed on BigQuery. `analyze` SHALL give the rate of the user's own project, per target, before anything is written.

#### Scenario: A direction falls under 95 %
- **WHEN** new cases bring Trino to 94 %
- **THEN** the test fails until the cases are proven or the direction leaves the list

#### Scenario: A project unlike the reference
- **WHEN** a user analyzes a project where 88 % of the expressions need nothing by hand
- **THEN** `analyze` says 88 %, and lists the rest with the reason

