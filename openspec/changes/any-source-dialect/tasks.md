Each task is a TDD cycle: **red** (the test fails for the expected reason), **green** (the smallest
change), **refactor**, then the whole suite. No change of behaviour without a test that failed first.

## 1. Safety: no silent wrong value

- [x] 1.1 Red: `tests/test_pairs.py`, one unit test per line of the table "Safety before the reader" of `design.md`: the finding must exist
- [x] 1.2 Green: use `portable: false` from every source (`_verdicts` in `sql_rewriter.py`); divisions and conditions too
- [x] 1.3 Red then green: a `date_add` or `date_trunc` that becomes a TIMESTAMP isn't written from Trino or Snowflake
- [x] 1.4 Store the result of `conformance/pairs.py` in `evidence_pairs.json`, and test that `wrong` is 0 for the 20 pairs (255 today)
- [ ] 1.5 Lower "loud": 455 conversions refused by the engine at first, 278 now. Report them instead
- [ ] 1.6 The order of NULLs: `row_number() over (order by n)` is never reported, from BigQuery either. BigQuery puts them first, the others last. Red: cases with `order by n`, asc and desc, in a window and at the end of a query
- [x] 1.7 `right(s, 1)` from BigQuery to ClickHouse counts bytes: `right('café', 1)` isn't `é`. The cases all end in ASCII. Red: a case with an accent at the end, then `rightUTF8`. Needs BigQuery: ask
- [ ] 1.8 `substr(s, -2)` to ClickHouse has the same hole: it is written `SUBSTRING(s, -2)`, in bytes, and no case ends with an accent. Needs BigQuery: ask

## 2. The reader, on ClickHouse

- [ ] 2.1 Write `conformance/cases_clickhouse.yml`: 60 functions, as in the official documentation, with NULL and the edges
- [ ] 2.2 Red: unit table `tests/test_reader_clickhouse.py`, ClickHouse SQL -> BigQuery expression, and what the reader must refuse
- [ ] 2.3 Green: `dbt_portable/readers/clickhouse.py`, one function at a time
- [ ] 2.4 Plug it into `SqlRewriter` in place of the `source == "bigquery"` conditions; the BigQuery tests must not change
- [ ] 2.5 Execute ClickHouse -> Snowflake, DuckDB, Postgres, Trino; publish the rates; 95 % or the list of what is missing

## 3. The other sources, one pull request each

- [ ] 3.1 Trino
- [ ] 3.2 Postgres, with the division
- [ ] 3.3 DuckDB
- [ ] 3.4 Snowflake (emulator)

## 4. A whole project

- [ ] 4.1 `examples/fuel` migrated to ClickHouse, then from there to Snowflake: same tables as BigQuery
- [ ] 4.2 README: the rates per pair, and what isn't proven
