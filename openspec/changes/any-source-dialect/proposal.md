## Why

The tool accepts any source, but only knows BigQuery's. Measured on 2026-12-24: SQL that gives the
right value on the source, converted, then executed on the target.

| Source -> target | Cases | Right | Manual | Fails | **Wrong value** |
|---|---|---|---|---|---|
| ClickHouse -> Snowflake | 183 | 75 | 89 | 11 | **8** |
| ClickHouse -> DuckDB | 183 | 78 | 86 | 13 | **6** |
| ClickHouse -> Postgres | 183 | 66 | 88 | 19 | **10** |
| ClickHouse -> Trino | 183 | 73 | 89 | 16 | **5** |
| DuckDB -> Snowflake | 191 | 141 | 39 | 5 | **6** |
| DuckDB -> Postgres | 191 | 125 | 37 | 21 | **8** |
| DuckDB -> Trino | 191 | 140 | 30 | 15 | **6** |
| DuckDB -> ClickHouse | 191 | 76 | 52 | 37 | **26** |
| Snowflake -> DuckDB | 183 | 143 | 30 | 7 | **3** |
| Snowflake -> Postgres | 183 | 120 | 22 | 28 | **13** |
| Snowflake -> Trino | 183 | 134 | 18 | 20 | **11** |
| Snowflake -> ClickHouse | 183 | 73 | 35 | 50 | **25** |
| Postgres -> DuckDB | 185 | 157 | 21 | 7 | 0 |
| Postgres -> Snowflake | 185 | 147 | 22 | 9 | **7** |
| Postgres -> Trino | 185 | 119 | 22 | 34 | **10** |
| Postgres -> ClickHouse | 185 | 55 | 43 | 65 | **22** |
| Trino -> DuckDB | 186 | 149 | 13 | 6 | **18** |
| Trino -> Snowflake | 186 | 136 | 29 | 8 | **13** |
| Trino -> Postgres | 186 | 115 | 23 | 29 | **19** |
| Trino -> ClickHouse | 186 | 57 | 35 | 55 | **39** |

255 conversions return another value and nobody is told: 150 are not even reported, 105 are
written. This breaks the first rule of the project.

## What Changes

1. **First, safety**: from any source, what is known to return another value is reported, never
   written silently.
2. **Then, the rate**: equivalences executed on every engine say what a source's SQL means. The
   rules of the targets, already proven, are reused as they are.
3. The evidence says which source it is about.

## Capabilities

### Modified Capabilities
- `dialect-knowledge`: executed equivalences, and cases written in each source's own SQL.
- `rewrite-strategies`: evidence is used from every source.

## Impact

- `sql_rewriter.py` and `sql_detector.py`: every `source == "bigquery"` condition is reviewed.
- Some conversions written today become manual until they are proven.
- No BigQuery needed for these cases: the source engine gives the expected value.
- Comes after `raise-automatic-rate`, except its section 1 (safety), which can come first.
