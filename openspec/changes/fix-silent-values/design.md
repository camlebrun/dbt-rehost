## Context

One case per function said nothing of the text inside a format, of a NUMERIC with decimals, or of the session.

## Decisions

### Where it stands in the arbitration
Steps 2 and 3. sqlglot's translation is kept, with the letters in quotes. The rest are hand-written rewrites in
`dbt_portable/dialects/`, by abstract function per dialect, **never per pair**. All are run-verified, and emulator-verified on Snowflake.

### Text has its own evidence
`%Y-%m-%d` proves nothing of `%Y-%m-%dT`. The key of a format with letters ends with `text`: without a case, it is reported.

### On Snowflake, the text stays out of the format
The emulator only reads `"T"`. `CONCAT('Day ', TO_CHAR(d, 'DD'))` means the same on both. To read a date with another text in its
format can't be proven there: it is left by hand.

### Rounding is said, not changed
BigQuery divides a NUMERIC exactly and two INT64 as a FLOAT64: 867.285 rounds to 867.29 or to 867.28. The SQL doesn't show the types.

| Alternative | Why not |
|---|---|
| Always divide as a decimal | wrong for two INT64 |
| Leave every such rounding by hand | the difference is one unit of the last decimal, on halves only |

### A session that isn't UTC
Paris on DuckDB, Postgres and Trino. The emulator of Snowflake only has UTC, and ClickHouse keeps the zone of its server: what reads
the session there isn't seen.

## Risks / Trade-offs

- [More lines to check in the report] → only for `round` with a division or an average.
- [`date_trunc('month', d)` from Postgres to Snowflake is now by hand] → its proof held only in UTC.
