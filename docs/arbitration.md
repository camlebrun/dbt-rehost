# Why wasn't this fixed?

A rewrite that compiles but returns another value is worse than no rewrite: nobody sees it.
So dbt-portable tries four steps in a fixed order, and leaves the rest to you.

## The order

For each expression a target dialect doesn't read the way the source does:

1. **dbt macro.** `dbt.dateadd`, `dbt.cast`... Used when its arguments map one to one, and
   when what it renders is right on every dialect of the run. `coexist` writes the macro;
   `migrate` writes the SQL it renders on the target.
2. **sqlglot translation.** Used when sqlglot understands the whole expression, reads its own
   translation back unchanged, and dbt compiles it on every dialect.
3. **Hand-written rewrite.** Used only with the recorded result of a real execution. There is
   one today: `approx_quantiles(x, n)[offset(k)]` to DuckDB.
4. **Your own strategy**, from [a rule file](../README.md#add-your-own-rules), once dbt
   compiles it on every dialect.

If a step has no answer for one of the targets, nothing is written for that expression. It is
reported.

YAML is different: `properties.yml` can't use the `dbt.*` macros. Contract and seed types are
written with the types each adapter really renders: as a `target.type` condition by `coexist`,
plainly by `migrate`.

## Functions that look the same and aren't

`native.py` covers BigQuery functions whose macro or translation returns another value:
`timestamp_diff` counts whole hours where most `DATEDIFF` count the hours crossed, `week` starts
on another day. What it writes by hand is executed on DuckDB by `tests/test_native_values.py`.
For a target where it was never executed, Snowflake first, `migrate` only proposes that SQL in
the report and the finding stays manual. To have it written, execute it there, then add the
target to `EXECUTED_TARGETS`.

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
| configuration warning | **No** | Pick an incremental strategy that every dialect supports |

"Yes" applies to `coexist` and `migrate`. `analyze` never changes your files, and doesn't
compile the translations either: it can announce one that `coexist` then refuses to write.
BigQuery's `initcap` to DuckDB is such a case, because its translation contains `{#`, which
Jinja would read as a comment.

## Common cases left to you

| Finding | Why |
|---|---|
| `date_trunc`, `split_part`, `listagg`... | The argument order or the result type changes between dialects. A swapped argument breaks the data, not the build |
| `safe_cast` to Postgres or ClickHouse | dbt's macro becomes a plain `cast` there: it fails on a bad value instead of returning NULL |
| `float64` to Snowflake, Trino or ClickHouse | A bare `decimal` has no decimals there: `1.9` would lose its fraction |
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
