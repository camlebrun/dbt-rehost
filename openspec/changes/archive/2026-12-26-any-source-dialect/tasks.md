Each task is a TDD cycle: **red** (the test fails for the expected reason), **green** (the smallest
change), **refactor**, then the whole suite. No change of behaviour without a test that failed first.

## 1. Safety: no silent wrong value

- [x] 1.1 Red: `tests/test_pairs.py`, one unit test per line of the table "What was wrong at first" of `design.md`: the finding must exist
- [x] 1.2 Green: use `portable: false` from every source (`_verdicts` in `sql_rewriter.py`); divisions and conditions too
- [x] 1.3 Red then green: a `date_add` or `date_trunc` that becomes a TIMESTAMP isn't written from Trino or Snowflake
- [x] 1.4 Store the result of `conformance/pairs.py` in `evidence_pairs.json`, and test that `wrong` is 0 for the 20 pairs (255 today)
- [ ] 1.5 Lower "loud": 455 conversions refused by the engine at first, 278 now. Report them instead
- [x] 1.6 The order of NULLs: `row_number() over (order by n)` was never reported, from BigQuery either. BigQuery puts them first, the others last. Red: cases with `order by n`, asc and desc, in a window and at the end of a query
- [x] 1.7 `right(s, 1)` from BigQuery to ClickHouse counts bytes: `right('café', 1)` isn't `é`. The cases all end in ASCII. Red: a case with an accent at the end, then `rightUTF8`. Needs BigQuery: ask
- [x] 1.8 `substr(s, -2)` to ClickHouse had the same hole: a case with an accent, then `rightUTF8`
- [x] 1.9 Two executed halves: match the source's SQL of a case, write the target's (`chain.py`)
- [x] 1.10 Types from `target/catalog.json` (`catalog.py`)
- [x] 1.11 The 17 wrong values found with `natural.yml`: `startsWith` from ClickHouse, `round(n / 2.0, 1)` from Postgres, `min(d)` from Snowflake, `d + interval` to Snowflake, days between dates in parentheses to Trino. Red: one test per family. Done when `pairs.py` finds 0

## 2. The floor

Measured with types, for each of the two sets. 18 of the 40 were under 95 % on 2026-12-24, none at the end of that day (95.5 % at least).

- [x] 2.1 Red: `test_at_least_95_percent_with_types[pair-set]` in `tests/test_pairs.py`, from `evidence_pairs.json`
- [x] 2.2 Mark those under the floor `xfail(strict=True)`: a mark must go as soon as its pair gets there

## 3. The SQL people write, one source at a time

For each: a line in `equivalents.yml`, executed; a rule only if no line can say it. `pairs.py SOURCE TARGET --details` to check.

- [x] 3.1 From ClickHouse (88 to 92 %, 4 to 7 cases short): text functions in bytes (`left`, `right`, `substring`, `position`), `isNull`, `JSONExtractString`, `splitByChar(...)[1]`, `avgIf`, `quantileExact`; `match` and `length` to Snowflake
- [x] 3.2 From Postgres (90 to 94 %, 1 to 5 cases short): `n / nullif(m, 0)`, `date_trunc('month', d)`, `d - interval '7 days'`, `n::numeric / 2`, `j::json ->> 'k'`, `to_timestamp`, `~` and `ilike`, `initcap`
- [x] 3.3 From Trino to Postgres (94.6 %, 1 case short): `date_diff('month', ...)`, `from_unixtime`, `concat`

- [x] 3.4 Two wrong values the cases didn't see: `(array_agg(s order by id desc))[1]` from Postgres when a key is NULL, and the text of a JSON object. The cases now have both

## 4. The SQL this tool writes

- [x] 4.1 From DuckDB (92 to 94 %): JSON read with `->`, weeks that start on Sunday, `last_value(... ignore nulls)`
- [x] 4.2 From Postgres to Snowflake and Trino (94 to 95 %): `to_timestamp` with a format, `cast(... as decimal)`, percentiles
- [x] 4.3 From Snowflake to ClickHouse, from Trino to ClickHouse and Snowflake (94 to 95 %): 1 or 2 cases short

- [x] 4.4 A lack of memory on ClickHouse isn't stored as a refusal, and its own logs are off (`engines.sh`)

- [x] 4.5 `from_iso8601_timestamp` from Trino had no case: NULL on ClickHouse, microseconds on DuckDB and Postgres. Red: a case with an offset and a fraction
- [x] 4.6 A function never executed for the pair is reported (`executed.json`, written by `pairs.py`)

## 5. From BigQuery

Follows `raise-automatic-rate`, which has its own tasks. 163 of 171 are needed: DuckDB is there, Trino is 3 short, Postgres 4, ClickHouse 7, Snowflake 8 (before the campaign of this change). New cases need BigQuery: ask.

## 6. Close

- [x] 6.1 README: the rates per pair, with and without types, what isn't proven (Snowflake is an emulator), and the list of what stays manual with the reason
- [ ] 6.2 `examples/fuel` migrated to ClickHouse, then from there to Snowflake: same tables as BigQuery
- [x] 6.3 The five directions to BigQuery: a change of its own, since they need BigQuery

Stays manual, by decision: a type that decides and isn't known, a TIME as a result on ClickHouse, a format held in a column.

## Closed without doing (2026-12-26)

The boxes above stay unchecked: this was not done.

- 1.5: fewer conversions refused by the target. What remains refused stops the build, so it is not silent.
- 6.2: `examples/fuel` in two steps. A conversion is measured in one step only.
- Removed from the specs: the expected failures under 95 % (no pair is under), and BigQuery as never measured.
