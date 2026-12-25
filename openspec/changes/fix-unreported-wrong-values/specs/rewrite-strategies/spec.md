## ADDED Requirements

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

## MODIFIED Requirements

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
