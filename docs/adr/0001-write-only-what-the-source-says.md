# 1. Write only what the source says

Date: 2026-12-27. Status: accepted.

## Context

The tool reads SQL and, with `migrate`, the types of the columns. It never reads a row. Some constructs need a choice
that neither gives: `price::numeric` keeps every decimal on Postgres, DuckDB needs a number of them.

Two defaults were considered and measured on DuckDB 2.0.1:

- `decimal(38, 10)` overflows on the product of three values of 1234.5.
- `decimal(30, 8)` holds it, and overflows with 100000.

No fixed type is safe for every value, and the values aren't read.

## Decision

A rewrite uses what the source says, and never supplies what it doesn't.

1. **The source says it** (a declared `numeric(p, s)`, a known type): write it, after the same values were executed on
   both engines.
2. **It can't be said on the target without a choice**: write nothing, leave the line by hand, and give the suggested SQL
   with the choice named.
3. **A rewrite could give another value**, even on rare data: don't write it. Leave the line by hand, give the SQL, and say
   when it would differ.
4. **What the tool writes or keeps and is later seen to differ**, such as a rounded division, is listed to check.
5. **Never silent.** What is neither proven nor written is on screen and in the report.

A default is not chosen for the user, even with a warning.

## Consequences

- Fewer lines are rewritten: a `numeric` without precision stays by hand.
- A rewrite can be trusted without knowing what was assumed: nothing was.
- To rewrite more, make the source say more, such as a declared precision, or let a project add its own rule.
- A later need for a default is a new decision, which replaces this one.

## Applied so far

The same rule already leaves to a human what a column type decides when it isn't known, and reports a function that was
never executed. It is the reason of [the order of arbitration](../arbitration.md).
