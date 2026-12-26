Each task is red, green, then the whole suite. Section 1 comes first: it is about wrong values, not a rate.

## 1. What nobody sees

- [x] 1.1 Run the cases on a text and on a number instead of a date, on both sides. Report without a type what gives another value in silence: one case, from ClickHouse
- [x] 1.2 Red: `config(post_hook=...)` with Jinja in it. Green: `}}` in a string or a dict doesn't end a block, for the SQL of the file and for the SQL in Jinja strings
- [x] 1.3 Run the 20 pairs again (`equivalents.py`, `pairs.py`). The rates may go down: publish them

## 2. The types

- [x] 2.1 Check `adapter.get_column_schema_from_query` on DuckDB, Postgres, Trino, ClickHouse and the emulator: every type, no row read
- [x] 2.1b Red: Snowflake's `FIXED` is not an integer. Postgres by `pg_typeof`
- [ ] 2.1c The decimals on Snowflake, by `describe result`: the emulator refuses it, so on a real account
- [x] 2.2 `dbt-portable types`: inputs, CTEs, result, per model, in `.dbt_portable/types.json`, with a hash
- [x] 2.3 `SqlRewriter` takes the map of the model; the alias exclusion stays for the catalog and the YAML only
- [ ] 2.4 Without the file: the YAML, then the catalog
- [x] 2.5 BigQuery by dry run. Ask before running it

## 3. Proof

- [x] 3.1 `examples/fuel`, `migrate`: same values on the engines, and the table of `proposal.md` measured by the tool
- [ ] 3.2 The share of known types in the report and in the README
- [x] 3.3 Then go back to `real-project-coverage`, 3.1

## Closed without doing (2026-12-26)

The boxes above stay unchecked: this was not done.

- 2.1c: decimals on a real Snowflake account, none available.
- 2.4: the `data_type` of the YAML as a source of types. Without the database, only `target/catalog.json` is read.
- 3.2: the share of known types in the README. The report gives the models whose types are known.
- Removed from the specs: types from the YAML, and `analyze` and `migrate` staying offline (see `types-in-migrate`).
