## Context

`column_types` gives one map for the whole project, name -> type. A name with two types is dropped, and so
is any name given again by an alias in the file. On `examples/fuel` that leaves 40 % of the references with
a type. `SqlRewriter` already takes a map: giving it one per model doesn't change how rewrites are chosen.

## Goals / Non-Goals

**Goals:** the rate "with types" on a project that has no catalog. No unknown type passed over in silence.

**Non-Goals:** `coexist`. Comparing data. Guessing a type.

## Decisions

### The database, not inference
| Option | References typed on `fuel` | Verdict |
|---|---|---|
| Catalog, one map | 40 % | today |
| sqlglot, from the compiled SQL | 95 %, one model of 11 refused | no wrong type in 96 checked, but a second engine to trust |
| **The source database** | 96 % | exact by definition, and it still exists when one migrates |

Inference isn't built. It would come back only if users can't connect to their source.

### A map per model, by name
For each model, the types of its inputs, of each of its CTEs and of its result are put together. A name with
one type gets it. A name with two (`station_id`, text then integer in a staging model) stays unknown, so
manual. Following each scope would type the last 4 %: not worth its complexity now.

### A command of its own, and a file
`dbt-portable types` connects to the source and writes `.dbt_portable/types.json`, which `analyze` and
`migrate` read. They stay offline, repeatable, and usable in CI. The file holds names and types, never
data. `analyze` doesn't compile, so it keeps a hash of what decides the compiled SQL: the file of the model and
the project's macros it calls. A model changed since is unknown, not stale.

Nobody describes a subquery, a lambda or the field of a struct: a name given again there is unknown too.

Order when several exist: this file, the `data_type` of the YAML, the catalog.

### Through dbt's adapter, except on Postgres and Snowflake
The project's own profile, by `adapter.get_column_schema_from_query` on an empty subquery (`where false limit 0`).
Tried on 2026-12-24 (a prototype, outside the repository): `examples/fuel` built on each engine, 48 queries, and
the 110 columns of the models compared with the types of their tables.

| Engine | Same type | What is wrong |
|---|---|---|
| DuckDB, ClickHouse, Trino | 110 of 110 | nothing |
| Postgres | 84 | 26 unknown: psycopg2 says `LONGINTEGER` for `bigint` |
| Snowflake (emulator) | 102 | **7 wrong**: `FIXED` for any number, so decimals were taken for integers. One more is an integer whose real type, `UBIGINT`, the tool doesn't know |
| BigQuery | 109 of 115, 6 unknown | nothing: 48 queries, 0 byte billed (2026-12-24, by the command itself) |

- **Postgres**: `pg_typeof` on the same empty subquery gives 110 of 110.
- **Snowflake**: `FIXED` is unknown, never an integer: a wrong type gives a wrong value in silence. To get the
  number of decimals, `describe result` should do. The emulator refuses it: to try on a real account.

## Risks / Trade-offs

- [BigQuery bills what is scanned] → a dry run gives the schema for free. Ask before each run, as elsewhere.
- [The models must exist in the source] → what can't be described is unknown, and the command lists it.
- [Reporting unknown types lowers the rate] → accepted: a silent wrong value is worse.
- [`types.json` shows column names] → the README says so, for who commits it.
