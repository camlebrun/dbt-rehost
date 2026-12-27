# Limits

## Not detected

- A comparison, such as `a / b >= 1.005`.
- A value rounded in another model than the one that divides.
- Operators of another source than Postgres.
- Your data. The tool never compares it: run your dbt tests on both sides.

## Listed to check

- **A division that is cut.** DuckDB, Snowflake's emulator and ClickHouse don't divide decimals as BigQuery, Postgres and
  Trino do. It is listed when `round`, `floor`, `ceil` or an integer cast holds a division or an average.
- **Lost decimals.** ClickHouse drops decimals of a division (`2.00 / 3` is 0.66), and Trino rounds the average of a
  decimal to the decimals of the column.

## Not proven

- `coexist` is outside the 95 % promise.
- Towards BigQuery, the cases were executed, no complete project was built.
- Snowflake is an emulator (fakesnow), never a real account.
- SQL held in a Jinja string is reported, never rewritten.
- `verify` needs a connection if your models query the warehouse while compiling.
- Some rules only exist from BigQuery to DuckDB, such as the check of decimal contracts.

## Left to you

| What | From | Why |
|---|---|---|
| A JSON field read as text (`->>`, `JSONExtractString`) | ClickHouse, DuckDB, Postgres, Snowflake | An object, its spaces or `1.50` don't come out the same |
| `left`, `right`, `substring`, without `UTF8` | ClickHouse | They count bytes, and can cut a character in two |
| `n::numeric / 2`, `cast(n as decimal)` | Postgres | The number of decimals differs |
| `initcap` | Postgres to DuckDB and Snowflake | Nothing proven |
| `to_timestamp`, `from_unixtime`, `from_iso8601_timestamp` | Postgres, Trino to ClickHouse and Snowflake | The time zone |
| `dateadd` on a day or a month, `to_char` of a date | Snowflake | Not proven on the emulator |
| `concat`, `date_diff('month', ...)`, `array_join(array_agg(...))` | Trino | NULLs, or months that aren't whole |
| A `TIME` as a result | all, to ClickHouse | Left to you by decision |
| `last_value(a) over (order by b)`, without `rows between ...` | to or from Snowflake | It reads the whole group, the others stop at the current row |
| `regexp_replace(a, b, c)` without `'g'` | DuckDB, Postgres to Snowflake and Trino | It replaces every match there, not the first one |
| `last_value(... ignore nulls)`, `repeat`, `ltrim(s, 'H')`, a cast of an invalid date | depends on the target | Missing or not proven there |

## Converted before this version?

Up to `v1.0.0`, these could give another value without being reported. In a project already converted, look for them:

| SQL | Target |
|---|---|
| `extract(week from d)`, `format_date('%U', d)` | DuckDB, Postgres, Trino |
| `greatest`, `least` with a NULL, `round(f)` of a float | Postgres, ClickHouse |
| `substr(s, 0, n)` | all |
| `first_value`, `last_value` with a NULL, `approx_quantiles` | ClickHouse |
| `last_value` without `rows between ...` | Snowflake |
| `regexp_replace(a, b, c)` without `'g'`, from DuckDB or Postgres | ClickHouse, Snowflake, Trino |

