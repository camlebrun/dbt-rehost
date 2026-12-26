## 1. The proof

- [x] 1.1 Sessions in Paris, and 7 cases: text in a format, a NUMERIC with decimals
- [x] 1.2 Ask, then `run.py --bigquery`: the 270 old values didn't change

## 2. The rewrites

- [x] 2.1 Red: letters in a format
- [x] 2.2 Red: decimals on ClickHouse
- [x] 2.3 Red: epochs on Trino, local time on DuckDB, `to_unixtime` from Trino
- [x] 2.4 Red: `round` over a division or an average

## 3. After

- [x] 3.1 `examples/retail`: no value differs without a line in the report, on DuckDB, Postgres, ClickHouse and Trino
- [x] 3.2 The 20 pairs, the README and `docs/verification.md`
- [x] 3.3 The three constructions that are refused without a word: an alias on ClickHouse, `date_diff(…, year)` in a contract on
  Postgres, `partition_by` on DuckDB

  Checked on 2026-12-26: `examples/retail`, converted, builds all three (fixed by #21 and #22).
