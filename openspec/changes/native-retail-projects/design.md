## Context

`conformance/project.py --retail` converts `examples/retail` from BigQuery, builds it on each target and compares the tables
to `expected_retail.json`.

## Goals / Non-Goals

**Goals:** 30 directions, BigQuery included, each in one conversion, with values compared.

**Non-Goals:** raising a rate, changing a rule, a real Snowflake account.

## Decisions

### Written by hand
Converting the BigQuery project with the tool would give SQL nobody writes, and the second conversion would measure the tool
against itself. Each project uses what its users write: `->>` and `jsonb` on Postgres, `arrayJoin` on ClickHouse.

### The same seeds and the same tables
Only `models/`, `snapshots/`, `tests/`, `macros/` and the YAML are per dialect. The seeds are copied at run time.

### To BigQuery
The tool has no rewrite executed towards BigQuery yet: these 5 directions are expected to be low. They are measured and
shown as they are. Each run is asked first, with `maximum_bytes_billed` of the profile (100 MB).

### The source is the reference
A migration has to keep the values of the database it leaves. Each converted project is compared to what the native project
gives on its own source, not to BigQuery. The native SQL is what people write there, never bent to imitate BigQuery.

### A native project is checked before it is converted
It builds on its source, and its differences with `expected_retail.json` are read one by one: each is a behaviour of the
engine (listed), or a mistake of the project (fixed).

### One source at a time
Postgres first, then DuckDB, Trino, ClickHouse, Snowflake. Each is a commit that can be merged alone.

## Risks / Trade-offs

- [SQL written by the maintainer of the tool may avoid what it can't convert] → each model keeps the constructs of its
  BigQuery version, in the native form. The tool is not run while a project is written.
- [Snowflake runs on an emulator] → said next to every number from or to it.
- [Trino runs out of memory] → never two runs on Trino at once.
