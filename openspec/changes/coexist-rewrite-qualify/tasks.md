Each task is red, green, then the whole suite. The proof comes before the rewrite.

## 1. The proof

- [x] 1.1 `conformance/queries.py`: convert each query once with `coexist`, and run it on the source and on every engine
- [x] 1.2 Queries whose inner expressions change with `coexist`: the order of NULLs, a function with a dbt macro
- [x] 1.3 Run it from ClickHouse, DuckDB and Snowflake: 0 different row
- [x] 1.4 Ask, then run the rewritten queries on BigQuery (`queries.py --bigquery`)
- [ ] 1.5 Ask, then compare the bytes read by both versions on a partitioned table of BigQuery, with a dry run

## 2. Names in quotes

- [x] 2.1 Red: `migrate` from BigQuery to Postgres with `` `Total` `` has the same name inside and outside
- [x] 2.2 Red: a reserved name, and a name that every dialect of the run writes the same way

## 3. The option

- [x] 3.1 Red: `--rewrite-qualify` on `coexist` and on `diff --mode coexist`, refused with `--mode migrate`
- [x] 3.2 Red: with the option, one text for the source and all the targets. Without it, reported, and the option is named
- [x] 3.3 Red: a source or a target that wasn't executed is reported by name
- [x] 3.4 Red: a condition on an alias, from DuckDB or Snowflake, is reported
- [x] 3.5 Red: targets that all have `QUALIFY` leave the file as it is
- [x] 3.6 Red: a second run changes nothing

## 4. On a project

- [x] 4.1 `project.py --coexist` uses the option. A small project from DuckDB: the same tables on DuckDB and Postgres
- [x] 4.1b After 1.4: `examples/fuel` has the same tables on DuckDB, ClickHouse, Postgres and Trino
- [ ] 4.2 Ask, then build the same files on BigQuery: the same tables as before
- [x] 4.3 The 3 `QUALIFY` of `dbt_fuel_project`: rewritten, and a second run changes nothing

## 5. Documentation

- [x] 5.1 `docs/arbitration.md`: the line that says two versions are needed is wrong
- [x] 5.2 `README.md`: the option, what it changes on the source, and when not to use it
- [x] 5.3 `docs/verification.md`: what was executed. `docs/promise-95.md` doesn't change: `coexist` stays outside the promise
- [x] 5.4 `/verify`, then `openspec validate --all --strict`
