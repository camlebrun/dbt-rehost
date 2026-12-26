## Context

See the archived change `keep-decimal-division`.

## Goals / Non-Goals

**Goals:** no silent wrong value on the rows on the edge.

**Non-Goals:** making the SQL exact; a comparison, or a value cut in another model.

## Decisions

- **One group agrees, the rest is said.** BigQuery, Postgres and Trino gave the same values. A property of each dialect,
  no table per pair.
- **Edges are tested apart from the rates.** The rates measure SQL people write; these values are chosen to fail. The
  rule for them is stricter than a rate: none may be silently wrong. The README says so.

## Risks / Trade-offs

- [A notice where the values agree] → a line to read, nothing rewritten.
- [Snowflake is only an emulator] → a real account divides NUMBER in fixed point: the notice can be superfluous there.
