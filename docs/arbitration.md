# Why wasn't this fixed?

A rewrite that compiles but returns another value is worse than no rewrite: nobody sees it.
What the source doesn't say isn't supplied either: see [ADR 1](adr/0001-write-only-what-the-source-says.md).
So dbt-portable tries four steps in a fixed order, and leaves the rest to you.

## The order

For each expression a target dialect doesn't read the way the source does:

1. **dbt macro.** `dbt.dateadd`, `dbt.cast`... Used when its arguments map one to one, and
   when what it renders is right on every dialect of the run. `coexist` writes the macro;
   `migrate` writes the SQL it renders on the target.
2. **sqlglot translation.** Used when sqlglot understands the whole expression, reads its own
   translation back unchanged, and dbt compiles it on every dialect.
3. **Hand-written rewrite**, from `dbt_portable/dialects/`. Used only with the recorded result of
   a real execution.
4. **Your own strategy**, from [a rule file](../README.md#add-your-own-rules), once dbt
   compiles it on every dialect.

From BigQuery, each step must also have returned BigQuery's values on the target, for every
function listed in `conformance/cases.yml`. A step that returned something else is skipped and
the next one is tried. If none is right, the finding stays manual and the report says what came
back.

A function that isn't in that list was never executed: it stays manual too, even when the target
reads the same text. The report says `never executed from bigquery to postgres`, with sqlglot's
translation when there is one. Only what changes at each run, such as `current_date()`, can't have a
case, and isn't reported for that.

If a step has no answer for one of the targets, nothing is written for that expression. It is
reported.

YAML is different: `properties.yml` can't use the `dbt.*` macros. Contract and seed types are
written with the types each adapter really renders: as a `target.type` condition by `coexist`,
plainly by `migrate`.

## Functions that look the same and aren't

Some SQL compiles unchanged on the target and returns another value. Only execution shows it:

| BigQuery | Elsewhere |
|---|---|
| `timestamp_diff` counts whole hours | Most `DATEDIFF` count the hours crossed |
| `length` counts characters | ClickHouse counts bytes |
| `a / b` on integers keeps the decimals | Postgres and Trino drop them |
| `extract(week from d)` counts from Sunday, and starts at 0 | The others count from Monday |
| `greatest(a, b)` is NULL as soon as one is | Postgres and ClickHouse ignore the NULL |
| `substr(s, 0, 2)` starts at the first character | The others start one before it, and give one less |
| `a = b` in a SELECT is a BOOL | ClickHouse gives 0 or 1 |
| `unique_key` replaces the rows of an incremental model | Trino appends them again, unless the strategy is `merge` |

What was executed, on which version and when, is in `dbt_portable/evidence.json`. It is written
by `conformance/run.py`, never by hand, and a test fails when a rule no longer writes the SQL
that was executed.

## What the report says

| Support | Fixed? | What to do |
|---|---|---|
| native macro | Yes | Nothing |
| sqlglot rewrite | Yes, once it compiles | Check the value on the target |
| hand-written rewrite | Yes | Nothing |
| registered rewrite strategy | Yes, once it compiles | It comes from your rule file |
| `target.type` ternary | Yes | Nothing |
| macro available, manual rewrite | **No** | Use the macro shown, and check the order of its arguments |
| no macro, manual rewrite | **No** | Write it yourself, see below |
| configuration warning | **No** | Pick an incremental strategy that every dialect supports, or add the missing one |

"Yes" applies to `coexist` and `migrate`. `analyze` never changes your files, and doesn't
compile the translations either: it can announce one that `coexist` then refuses to write.
BigQuery's `initcap` to DuckDB is such a case, because its translation contains `{#`, which
Jinja would read as a comment.

## Common cases left to you

| Finding | Why |
|---|---|
| `date_trunc`, `split_part`, `listagg`... | The argument order or the result type changes between dialects. A swapped argument breaks the data, not the build |
| `safe_cast` to a type that wasn't executed | dbt's macro can become a plain `cast`: it fails on a bad value instead of returning NULL |
| `to_json_string`, `json_value_array` | The spacing of the text, or the result for a missing key, changes |
| `* except` to Postgres or Trino | It doesn't exist there: list the columns |
| "never executed from bigquery to ..." | Nobody saw its value there. Compare it yourself, or add a case to `conformance/cases.yml` |
| `a in unnest(b)` | BigQuery alone reads it. A list, `unnest([1, 2])`, is rewritten |
| `QUALIFY` to Postgres or Trino, with `select *`, `distinct`, `order by` or `limit`, a column without a name, or an alias in its window | A subquery could give other rows or one more column. The reason and what to write are in the report |
| `QUALIFY` with `coexist` | The subquery works everywhere, but the source would run new SQL too: ask for it with `--rewrite-qualify`. A dialect of the run that never executed it is named in the report |
| `qualify n = 1` with `coexist`, from DuckDB or Snowflake, where `n` is an alias | If the table has a column `n`, they filter on it, and the subquery on the alias: the tables of the source could change |
| `json_query`, `json_extract` | A JSON `null` comes out as the text `null` instead of NULL, and `1.50` as `1.5` |
| SQL in a Jinja string, `{{ my_macro("ifnull(a, b)") }}` | What the macro does with it can't be known |
| `a / b` when an operand can't be read | Cast the first one to a float yourself |
| Regular expressions to or from Snowflake | `REGEXP_LIKE` must match the whole string there, and only a part of it elsewhere |
| Lowercase quoted names to Snowflake | Unquoted names are stored in upper case: the quoted one would not be found |
| Function unknown to sqlglot | Often a UDF. Check that it exists on the target |
| SQL containing `{% if %}` or `{% for %}` | It has no single SQL text to translate |
| "does not compile on every dialect" | dbt did not return the translation as is |

## Fixing it yourself

- **Once**: write a `{% if target.type == '...' %}` block. dbt-portable doesn't touch SQL
  already inside one.
- **Everywhere**: register a strategy. It is applied to the whole project, and `rules list`
  shows it.

Then run the model on each warehouse and compare the values. `dbt-portable verify --update`
saves the compiled SQL, so that `verify` warns you if it changes later.
