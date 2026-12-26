# What was tested before each merge

What was run, on which engine, and what wasn't. The newest first. The rates per direction are in the
[README](../README.md#from-another-source-than-bigquery).

## 2026-12-26: BigQuery as a target, the 30 directions

Each cell is the share, in %, of the cases that are right without hand work, in one conversion.

- The **BigQuery row** is another measure: the share of BigQuery functions whose rewrite is proven on the target.
- Snowflake is an emulator, never a real account.
- These are fragments of SQL, not a complete project.

### SQL people write, with the types

| From \ to | BigQuery | ClickHouse | DuckDB | Postgres | Snowflake | Trino |
|---|---|---|---|---|---|---|
| **BigQuery** | – | 95.4 | 97.9 | 97.9 | 95.0 | 97.5 |
| **ClickHouse** | 95.8 | – | 95.8 | 95.8 | 95.8 | 95.8 |
| **DuckDB** | 100.0 | 98.4 | – | 98.4 | 99.2 | 96.7 |
| **Postgres** | 97.5 | 95.8 | 97.5 | – | 95.8 | 96.6 |
| **Snowflake** | 96.6 | 96.6 | 99.1 | 97.4 | – | 96.6 |
| **Trino** | 95.8 | 95.8 | 97.5 | 95.8 | 96.6 | – |

### SQL this tool writes, with the types

| From \ to | BigQuery | ClickHouse | DuckDB | Postgres | Snowflake | Trino |
|---|---|---|---|---|---|---|
| **BigQuery** | – | 95.4 | 97.9 | 97.9 | 95.0 | 97.5 |
| **ClickHouse** | 99.6 | – | 98.9 | 99.3 | 97.5 | 97.5 |
| **DuckDB** | 99.7 | 96.9 | – | 99.7 | 97.6 | 98.3 |
| **Postgres** | 100.0 | 97.2 | 99.0 | – | 96.5 | 97.6 |
| **Snowflake** | 100.0 | 97.9 | 100.0 | 99.6 | – | 98.6 |
| **Trino** | 99.7 | 96.5 | 99.3 | 99.3 | 97.2 | – |

### SQL people write, without the types

| From \ to | BigQuery | ClickHouse | DuckDB | Postgres | Snowflake | Trino |
|---|---|---|---|---|---|---|
| **BigQuery** | – | 95.4 | 97.9 | 97.9 | 95.0 | 97.5 |
| **ClickHouse** | 89.0 | – | 89.0 | 89.0 | 88.1 | 90.7 |
| **DuckDB** | 94.3 | 91.0 | – | 95.1 | 92.6 | 90.2 |
| **Postgres** | 90.7 | 88.1 | 91.5 | – | 88.1 | 89.8 |
| **Snowflake** | 92.3 | 94.0 | 96.6 | 94.0 | – | 95.7 |
| **Trino** | 83.2 | 85.7 | 84.9 | 86.6 | 86.6 | – |

No value differs in the 25 directions measured between the cases, with or without the types.

Also run: 1261 tests (1 skipped), `ruff`, `mypy`, `bandit`, `openspec validate --all --strict`, and `examples/fuel` from
BigQuery on DuckDB, Postgres, ClickHouse and Trino, with `migrate` and with `coexist`: same values.

### Not tested

- `migrate --target bigquery` was never run on a project, and nothing converted was built on BigQuery.
- The BigQuery forms of `equivalents.yml` were checked on the rows of `cases.yml` only.
- The order of NULLs: not tried with an `order by` on an alias.
- No complete project in the 30 directions.

## 2026-12-25: an exact count stays exact

From Postgres, `count(distinct x)` was written as an approximate count on the 4 other warehouses. Found on a complete
project converted to the Snowflake emulator: 48 customers for 49.

- 1243 tests, 1 skipped; `ruff`, `mypy`, `bandit`, `openspec validate`.
- The 20 pairs again: no value differs. Their counts don't move, the rows of the cases are too few to show this bug.
- `examples/fuel` from BigQuery: same values on DuckDB, Postgres, ClickHouse and Trino.
- Not tested: the complete Postgres project wasn't built again after the fix.

## 2026-12-25: `migrate` reads the types itself

`examples/retail`, converted from BigQuery to Postgres, and built there: 59 of 66 nodes, 3 models fail and 4 are skipped.
Then converted from Postgres, in three ways:

| Lines by hand | `types`, then `migrate --no-types` | `migrate` alone | `migrate`, Postgres out of reach |
|---|---|---|---|
| To ClickHouse | 33 of 391 | 33 of 391 | 41 of 387 |
| To DuckDB | 29 of 348 | 29 of 348 | 40 of 344 |
| Models whose types are known | 32 of 34 | 32 of 34 | 0 of 34 |

- The first two columns write the same files, `types.json` included.
- The two models without types are not built on Postgres. The report names them.
- Out of reach, the exit code is 0, and the screen and the report say why.
- A dry run, `diff` and `analyze` change no file of the project: tested on DuckDB.

### Not tested

- "Out of reach" is a closed port. A server that accepts the connection and never answers was only simulated, with a
  `dbt` that sleeps.
- Snowflake, Trino and ClickHouse as the source, with this command. `types` was tried on them before.
- Windows.

## 2026-12-25: ClickHouse

OpenSpec change: `fix-clickhouse`. A maintainer converted and built `examples/retail` on ClickHouse by hand.

| SQL | BigQuery | It gave, on ClickHouse |
|---|---|---|
| `select n + 1 as n, n * 10 as m`, n = 1 | m = 10 | 20: it reads the alias |
| `cast('1967-03-15' as date)` | 1967-03-15 | 1970-01-01 |
| `date_trunc`, `format_date`, `last_day` before 1970 | the date | another one, after 2100 |
| an empty field of a seed | NULL | an empty text |

**On every target**: `` order by `n` `` lost its `nulls first` when the quotes were removed. NULLs could come at the wrong end.

**Why it was missed.** No case had a date before 1970, and no project gave a column the name of an alias. Every case that reads a date
now runs a second time 60 years before, on every engine.

| Check | Result |
|---|---|
| Test suite | 1218 pass, 1 skipped |
| The cases, `conformance/run.py --bigquery` | 306 cases, and 96 of them again before 1970. BigQuery gave again the 304 values already stored |
| Aliases, `conformance/queries.py --bigquery` | 10 queries, the same rows on ClickHouse from the 5 sources |
| The 20 pairs, `conformance/pairs.py` | no wrong value, 95.8 % at worst with the types |
| `examples/fuel` with `migrate` | same tables on the five engines, 100 % automatic |
| `examples/retail` on ClickHouse | 13 tables of 19, with the values of BigQuery, once `asof left join` is written by hand in one model |

**Not seen**: the pairs don't run before 1970. What reads the time zone of the server on ClickHouse isn't measured either.

## 2026-12-25: fewer lines by hand

OpenSpec change: `fewer-lines-by-hand`. `examples/retail` was also converted and built by hand, on Postgres and DuckDB.

| Tables of `examples/retail` that aren't built, of 19 | Before | Now |
|---|---|---|
| Postgres | 9 | 3 |
| DuckDB | 14 | 3 |
| Trino | 10 | 4 |
| Snowflake (emulator) | not measured | 11 |

Left on purpose: `STRUCT` and `to_json_string`, arrays inside JSON, `insert_overwrite`.

**Wrong values found and removed**: `n / sum(n) over ()` gave 0 between two integers on Postgres and Trino. `lag` and `lead` gave 0 instead
of NULL on ClickHouse, for a column that isn't Nullable. `array_agg` to Snowflake left the NULLs out.

| Check | Result |
|---|---|
| Test suite | 1178 pass, 1 skipped |
| The cases, `conformance/run.py --bigquery` | 304 cases. BigQuery gave again the 277 values already stored |
| The 20 pairs, `conformance/pairs.py` | no wrong value, 95.8 % at worst with the types |
| Whole queries, `conformance/queries.py` | the same rows, with `migrate` and with `coexist`. BigQuery wasn't run again |
| `examples/fuel` with `migrate` | same tables on the five engines, 100 % automatic |

## 2026-12-25: values that differed without a word

OpenSpec changes: `example-retail`, `fix-silent-values`. `examples/retail`, a larger project, found values that `v1.1.0` gets wrong
and calls `run-verified`.

| SQL | Right | `v1.1.0` gave | On |
|---|---|---|---|
| `parse_timestamp('%Y-%m-%dT%H:%M:%SZ', x)` | 05:44:10 | 00:04:10 | Postgres |
| `cast(price as numeric)` | 74.23 | 74 | ClickHouse |
| `unix_seconds(t)`, session in Paris | the epoch | an hour less | Trino |
| `datetime(t, 'Europe/Paris')`, session in Paris | the time in Paris | the time in UTC | DuckDB |

**Why it was missed.** One case per function: a format without letters, a NUMERIC without decimals. And every session was in UTC.
Sessions are now in Paris on DuckDB, Postgres and Trino, and letters in a format need their own case.

**Said, not changed**: `round` over a division or an average. BigQuery divides a NUMERIC exactly and two INT64 approximately, so a
value exactly halfway can go to the other side. It is listed in "Rewritten, but to check".

| Check | Result |
|---|---|
| The cases, `conformance/run.py --bigquery` | 277 cases. BigQuery gave again the 270 values already stored |
| Test suite | 1120 pass, 1 skipped |
| The 20 pairs, `conformance/pairs.py` | no wrong value, 95.8 % at worst with the types |
| `examples/fuel` with `migrate` | same tables on the five engines, 100 % automatic |
| `examples/retail` with `migrate` | no value differs without a line in the report, on DuckDB, Postgres, ClickHouse and Trino |

**Still refused by the target without a line in the report**: an alias named as its column and used again (ClickHouse),
`date_diff(..., year)` in a contract (Postgres), `partition_by` with a field and a granularity (DuckDB).

**Not seen**: what reads the time zone of the session on Snowflake, whose emulator only has UTC, and on ClickHouse.

## 2026-12-25: `coexist --rewrite-qualify`

OpenSpec change: `coexist-rewrite-qualify`.

| Check | Result |
|---|---|
| Test suite | 1087 pass, 1 skipped |
| One text per source, `conformance/queries.py --bigquery` | from BigQuery and ClickHouse (17 queries), DuckDB and Snowflake (16): the same rows on the five engines, and on the source. BigQuery gave again the rows already stored |
| `migrate`, the same script | 14 queries, the same rows in the 8 directions, as before |
| A project of two models, one incremental, from DuckDB | same tables on DuckDB and Postgres, after a full refresh and after a second build |
| `examples/fuel` with `migrate` | same tables on DuckDB, Postgres, ClickHouse and Trino, 100 % automatic |
| The same with `coexist --rewrite-qualify` | same tables on DuckDB, Postgres, ClickHouse and Trino, 100 % automatic |
| The same files, built twice on BigQuery itself | same tables as before the conversion |

**Not run**: the bytes read on BigQuery for a partitioned table, before and after. Towards BigQuery,
`QUALIFY` stays as it is or is reported. Snowflake is the emulator.

**Found on the way**: with `migrate` too, a name in quotes that needs none (`` `Total` ``) lost them inside the subquery and not
outside, and Postgres refused it.

## 2026-12-25: nothing silent from BigQuery

OpenSpec change: `fix-unreported-wrong-values`. An audit of `v1.0.0` found values that differed without a word in the report.

| Check | Result |
|---|---|
| Test suite | 1067 pass, 1 skipped |
| The cases, `conformance/run.py --bigquery` | 270 cases on 12 rows. BigQuery gave again the values already stored for the 6 old rows |
| The 20 pairs, `conformance/pairs.py` | no wrong value, 95.7 % at worst with the types |
| Whole queries with `QUALIFY`, `conformance/queries.py --bigquery` | 14 queries, the same rows in the 8 directions |
| `examples/fuel` from BigQuery, `conformance/project.py` | with `migrate`, same tables on the five engines, 100 % automatic |
| The same with `--coexist` | same tables on DuckDB and ClickHouse. Postgres refuses the `QUALIFY` that is left by hand, as before. Trino wasn't built |

| From BigQuery to | Before | Now |
|---|---|---|
| ClickHouse | 163 of 171 | 206 of 215 (95.8 %) |
| DuckDB | 166 | 210 (97.7 %) |
| Postgres | 166 | 210 (97.7 %) |
| Snowflake (emulator) | 163 | 206 (95.8 %) |
| Trino | 165 | 209 (97.2 %) |

**Why it was missed.** From BigQuery, a function without a case passed in silence when the target reads the same text. And the only
row with a NULL was NULL everywhere: `greatest(7, null)` was never tried. Both are fixed, and a test checks the rows.

**Wrong values found and removed**: `extract(week)`, `format_date('%U')`, `greatest` and `least` with one NULL, `substr` from 0,
`round` of a float, `first_value` and `last_value` on a NULL (ClickHouse), `approx_quantiles` when the number of rows is a multiple
(ClickHouse), `last_value` without a frame (Snowflake, reported), a part of a date divided between Trino and Postgres (reported),
`regexp_replace(a, b, c)` without `'g'` from DuckDB and Postgres: it replaces the first match there, all of them on the others. It is written
for ClickHouse, and reported for Trino and Snowflake.

A copy of a real project, `migrate --dry-run` from BigQuery to DuckDB: none of its 151 SQL expressions is left by hand, as before.

**DuckDB 1.5 too.** The campaigns run on DuckDB 2.0.1. The 254 cases proven there give the same values on 1.5.6, the last version for
Python 3.10. CI found the one that didn't: `unnest(...) as v` gives a row there, so `AS _v(v)` is written.

Not tested, and known:

- The real project was converted, not built on the targets.
- Snowflake is an emulator.
- Trino runs out of memory (2 GB) when two campaigns follow each other: restart it before each one.
- `date_part(epoch_millisecond, n)` on a number, from Snowflake to ClickHouse, was known to differ without being reported. Not
  looked at here.

## 2026-12-24: 95 % in 25 directions, QUALIFY, and types on BigQuery

OpenSpec changes: `rewrite-qualify`, `raise-automatic-rate`, `real-project-coverage`, `types-from-the-source`.

| Check | Result |
|---|---|
| Test suite | 941 pass, 1 skipped |
| The cases, `conformance/run.py --bigquery` | BigQuery gave the values already stored; the rates are below |
| Whole queries with `QUALIFY`, `conformance/queries.py` | 14 queries, the same rows in the 8 directions |
| The 20 pairs, `conformance/pairs.py` | no wrong value, 95 % or more everywhere with the types |
| `examples/fuel`, with a `QUALIFY` model, built on BigQuery then converted | same values on the five engines, 100 % automatic |

| From BigQuery to | Before | Now |
|---|---|---|
| ClickHouse | 156 of 171 | 163 (95.3 %) |
| DuckDB | 163 | 166 (97.1 %) |
| Postgres | 158 | 166 (97.1 %) |
| Snowflake (emulator) | 155 | 163 (95.3 %) |
| Trino | 160 | 165 (96.5 %) |

**A wrong value found and removed.** `json_query` and `json_extract` were written for DuckDB, Snowflake and Trino, and gave the
text `null` where BigQuery gives NULL. They are reported now. `json_value` gives `1.5` for a number written `1.50` on
ClickHouse, DuckDB and Snowflake: it is in "Rewritten, but to check".

**Types on BigQuery.** `dbt-portable types` on `examples/fuel`: 109 of 115 columns as in the tables, 6 unknown, **0 wrong**, 48
queries, 0 byte processed and 0 billed.

**A real project** of 68 files, `migrate --dry-run` from BigQuery on copies: none of its 151 to 159 SQL expressions is left by
hand, to any of the five. Left: 2 to 7 settings or pieces of SQL in a Jinja string. Two of its three `QUALIFY` are ordered by
a column of their own group, so the report says that the row kept is any of them, on BigQuery too.

Not tested, and known:

- The real project was converted, not built on the targets.
- Snowflake is an emulator.
- `{% if x %}qualify`, without a space, isn't seen: the target refuses it, so the build fails.

## 2026-12-24: a project that dbt refuses on the target

OpenSpec change: `probe-outside-project`.

| Check | Result |
|---|---|
| Test suite | 850 pass, 1 skipped |
| The 20 pairs, `conformance/pairs.py` | no wrong value, same rates as before |
| `examples/fuel` from BigQuery, `conformance/project.py` | same values on the five engines, 100 % automatic |

`migrate --dry-run` on unchanged copies of a real project of 68 files. Before, there was no report to Postgres,
ClickHouse and Snowflake. Now there is one each time, and no file of the project was added or changed:

| To | By hand, from BigQuery | By hand, from DuckDB | Does dbt read the converted project? |
|---|---|---|---|
| ClickHouse | 2 of 82 | 2 of 97 | no: a macro has no branch for it |
| Postgres | 8 of 15 | 8 of 29 | no: the same macro |
| Snowflake | 5 of 15 | 5 of 11 | no: the same macro |
| Trino | 10 of 12 | 10 of 26 | yes |
| DuckDB | 5 of 10 | – | yes |

Once that macro is completed, in a copy, dbt reads the project on the three others too.

Not tested, and known:

- This project was converted and parsed, not built on the targets.
- Windows, where files are copied when links aren't allowed.
- A package that replaces macros of dbt is tested with a small local one, not with a published one.

## 2026-12-24: NULL and columns cast to a type of dbt

OpenSpec change: `real-project-coverage`, tasks 1.1 and 1.3.

| Check | Result |
|---|---|
| Test suite | 843 pass, 1 skipped |
| The 20 pairs, `conformance/pairs.py` | no wrong value, same rates as before |
| `examples/fuel` from BigQuery, `conformance/project.py` | same values on the five engines, 100 % automatic |

`migrate --dry-run` from DuckDB, on copies of a real project of 68 files. The 47 `cast(null as {{ dbt.type_*() }})`
that were left by hand are settled. What is still left:

| Target | By hand | `QUALIFY` | Incremental strategy | SQL in a Jinja string |
|---|---|---|---|---|
| Snowflake | 5 | 0 | 2 | 3 |
| Postgres | 8 | 3 | 2 | 3 |
| Trino | 10 | 3 | 4 | 3 |

Not tested, and known:

- **A project that dbt can't read on the target stops `migrate`, with no report**, `--dry-run` included. Here a macro
  refuses on purpose the engines it doesn't know: it was changed in the copies to Postgres and Snowflake.
- ClickHouse wasn't measured on this project: a source has a `database` that is undefined there, so dbt refuses it.
- This project was converted, not built on the targets.

## 2026-12-24: types read in the source database

OpenSpec change: `types-from-the-source`, tasks 2.1b to 2.3. `examples/fuel` built on each engine, then
`dbt-portable types`. The 110 columns of the models are compared with the types of their tables:

| Source | Same | Unknown | Wrong |
|---|---|---|---|
| DuckDB, Postgres, Trino | 104 | 6 | **0** |
| ClickHouse | 103 | 7 | **0** |
| Snowflake (emulator) | 70 | 40 | **0** |

Unknown: a name with two types in one model, and on Snowflake every number. What is left by hand, `analyze`,
without any type then with this file:

| From \ to | ClickHouse | DuckDB | Postgres | Snowflake | Trino |
|---|---|---|---|---|---|
| ClickHouse | – | 23 → 16 | 24 → 16 | 27 → 16 | 29 → 17 |
| DuckDB | 11 → 5 | – | 13 → 8 | 14 → 8 | 20 → 9 |
| Postgres | 25 → 11 | 21 → 10 | – | 24 → 11 | 27 → 12 |
| Snowflake | 19 → 12 | 16 → 10 | 16 → 9 | – | 22 → 14 |
| Trino | 21 → 10 | 24 → 11 | 22 → 10 | 19 → 11 | – |

**Values.** From DuckDB to Postgres, ClickHouse and Trino, converted with these types and built: the 11 models
hold DuckDB's values. The models with a line left by hand (3 or 5), and `stg_fuel__stations`, were replaced by
their version converted from BigQuery, so their own conversion from DuckDB is **not** proven by this.

**From BigQuery**, `conformance/project.py`: same values on the five engines, 100 % automatic, as before.

Not tested, and known:

- BigQuery as the source: nothing was run there.
- A real Snowflake account. `describe result` would give the decimals, but the emulator refuses it.
- `regexp_replace(a, b, c, 'g')` from DuckDB to ClickHouse is not reported, and ClickHouse refuses it: the build
  fails, no value is wrong. It was there before, with or without types.

## 2026-12-24: files with Jinja in a string, and numbers read as timestamps

OpenSpec change: `types-from-the-source`, section 1.

| Check | Result |
|---|---|
| Test suite | 719 pass, 1 skipped |
| `ruff`, `mypy`, `bandit`, `openspec validate --all --strict` | no error |
| The 20 pairs, `conformance/pairs.py` | no wrong value; 95 % or more everywhere with the types |

`examples/fuel`, converted with `migrate`, built twice, each table compared with BigQuery's:

| Target | Findings | Automatic | Tables |
|---|---|---|---|
| DuckDB | 88 | 100 % | same values |
| Postgres | 97 | 100 % | same values |
| ClickHouse | 99 | 100 % | same values |
| Trino (Iceberg) | 89 | 100 % | same values |
| Snowflake (emulator) | 90 | 100 % | same values |

A few averages differ by 0.0001, from rounding: at most 3 of 1,173 rows in a column.

### Files that couldn't be read

`{{ config(post_hook="... '{{ x }}' ...") }}` was cut at the first `}}`, and the file wasn't checked. Two
models of a real project, `dbt_results.sql` and `schema_history.sql`, are now read whole. With
`migrate --dry-run`, from DuckDB:

| Target | Rewritten | Left to a human |
|---|---|---|
| Postgres | 0 | 0 |
| ClickHouse | 0 | 47 |
| Snowflake | 0 | 47 |
| Trino | 2 | 47 |

The 47 are all `cast(null as {{ dbt.type_*() }})`. The rule for them is in another branch,
`feat/real-project-coverage`.

### An unknown type that gives a wrong value in silence

The SQL of the cases was run on the source, then on the target after conversion, with a text (a date, then
a date and a time) and a number in place of the date. One case returned another value where the tool would have
reported it with the type: `toUnixTimestamp64Milli(toDateTime64(n, 3, 'UTC'))` from ClickHouse, to DuckDB
and to Snowflake. It is now reported on every target when the type is unknown, so the rate from ClickHouse
without types goes down by 0.5 or 0.6 point.

One other value differs, and is **not** reported, with or without the type: `date_part(epoch_millisecond, n)` on a
number, from Snowflake to ClickHouse. The emulator accepts a number there; a real account wasn't tried.

Otherwise the value was the same, or the target refused the SQL, which the build shows.

### Not tested

- Nothing was run on BigQuery: its tables are the ones already stored.
- Snowflake is an emulator (fakesnow), never a real account.
- The two models were converted, not built on the targets.
- Aggregates and window functions were left out of the search for unknown types.
