Each task is red, green, then the whole suite. The cases come first: nothing is written before it is proven.

## 1. The cases

- [x] 1.1 A `queries` section in `conformance/`: whole statements, rows compared without their order, results written by the scripts
- [x] 1.2 The shapes to rewrite: a list of columns, `where`, a column that isn't selected, an alias, `group by`, two windows, a NULL condition, ties, a NULL key
- [x] 1.3 The shapes to refuse, with the wrong rows of sqlglot kept as tests: `limit`, `distinct`, a reused alias, `select *`
- [x] 1.4 Ask, then store the rows expected by BigQuery (`run.py --bigquery`)

## 2. The rewrite

- [x] 2.1 Red: the bounds of a `SELECT` with a `QUALIFY`: in a CTE, in a branch of a `union all`, at the end of a model
- [x] 2.2 Red: the three insertions. The Jinja, the comments and the layout don't move
- [x] 2.3 Red: a condition on an alias goes to the outer `where`
- [x] 2.4 Red: each shape that stays by hand, with its own advice. `coexist` still reports
- [x] 2.5 Red: only for a source and a target whose cases were executed
- [x] 2.6 Red: equal rows are in "Rewritten, but to check"

## 3. Proof

- [x] 3.1 The 6 directions from ClickHouse, DuckDB and Snowflake executed: 0 wrong row
- [x] 3.1b The 2 directions from BigQuery, after 1.4
- [x] 3.2 A model of `examples/fuel` with the shape of the real project. Ask, then build the expected tables again (`project.py --bigquery`)
- [x] 3.3 `migrate --dry-run` on a copy of `dbt_fuel_project`, to Postgres and Trino: read the SQL of the 3 models
- [x] 3.4 `/mesurer-sens`, then the README, `docs/arbitration.md` and `docs/verification.md`
- [x] 3.5 Remove section 2 of `real-project-coverage`
