## 1. Install only what was measured

- [x] 1.1 `sqlglot~=30.41.0` in `pyproject.toml`, and a test that the installed version is in the accepted range
- [x] 1.2 In a new environment that holds `sqlglot` 28.0.0: install, then `dbt-portable --version`

## 2. Show the wrong values (tests first, they fail)

- [x] 2.1 `tests/test_conformance.py`: each column of `cases.yml` is NULL at least once next to a value
- [x] 2.2 `tests/test_sql_rewriter.py`: the five examples of the proposal, on the five targets: right, or reported
- [x] 2.3 A function without evidence, from BigQuery: a manual finding, and a share under 100 %

## 3. The cases

- [x] 3.1 Rows with a NULL next to values in `cases.yml`
- [x] 3.2 Cases: `min`, `max`, `count` and their windows, `date_sub` with a number, `extract(week)` (2024-01-06, 2024-01-07, 2024-01-08, 2023-01-01), `substr(s, 0, 2)`, `x in unnest([..])`, `from unnest([..])`
- [x] 3.3 `function_key`: a start of 0 apart in `Substring`
- [x] 3.4 **Ask**, then `conformance/run.py --bigquery` for the expected values. Compare them with the table of the proposal: correct it if the documentation was wrong

## 4. The rules

- [x] 4.1 `greatest` and `least` on Postgres and ClickHouse
- [x] 4.2 `extract(week)` on the five targets
- [x] 4.3 `substr` from 0 on the five targets
- [x] 4.4 `x in unnest([a, b])`; an array column stays manual
- [x] 4.5 What else the new rows showed, corrected: `round` of a FLOAT64 (2.5 gave 2) on Postgres and ClickHouse, `first_value` and `last_value` that skip NULL on ClickHouse, `format_date('%U')`, `array_agg(a order by b)` on ClickHouse, `unnest(...) with offset` now reported
- [x] 4.6 `from unnest([..]) as x` on Trino, ClickHouse and Snowflake, `approx_quantiles` on ClickHouse, `last_value` without a frame for Snowflake (reported), `first_value` from ClickHouse
- [x] 4.7 Between the others: a part of a date divided, from Trino to Postgres and back (`day_of_year(d) / 7`): reported
- [x] 4.8 `regexp_replace` from DuckDB and Postgres: the first match, or all of them with `'g'`

## 5. Nothing silent from BigQuery

- [x] 5.1 `_check_expression`: from BigQuery, a function without evidence is reported, with sqlglot's translation as a proposal. A registered strategy is still written
- [x] 5.2 The same with `coexist`
- [x] 5.3 `examples/fuel`, `examples/shop` and a copy of the real project: list the new manual lines. Add a case for the common ones

## 6. Measure again

- [x] 6.1 `conformance/run.py` on the five targets, then `equivalents.py`, `pairs.py` and `queries.py`, in that order, never two on Trino
- [x] 6.2 `conformance/project.py`, with `migrate`: same tables as on BigQuery. With `--coexist`, Postgres refuses the `QUALIFY` left by hand, as on `main`
- [x] 6.3 A direction under 95 %: show the numbers and ask. Don't relax a proof

## 7. Say it

- [x] 7.1 README: "95 % of the cases measured", the new rates, and the functions to look at in a project already converted
- [x] 7.2 `docs/arbitration.md` and `docs/verification.md`
- [x] 7.3 The `verify` skill, then `openspec validate --all --strict`
