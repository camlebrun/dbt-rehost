## Why

ClickHouse truncates a decimal division: `z / 3` is 0.6666 there and 0.666667 on the others. To and from ClickHouse,
`x / 3` and `avg(x)` without `round` around are silent today.

## What Changes

- What differs on ClickHouse without any rounding is measured, then said or written down as a known limit.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: a decimal division is said from and to ClickHouse.

## Impact

`sql_rewriter.py`, `conformance/` rows on the edge, README.
