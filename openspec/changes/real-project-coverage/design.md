## Context

A rate on our cases says that what we know is right. It doesn't say how much of a real project we
know. Four families of wrong values were found on 2026-12-24 outside the first cases, by looking elsewhere.

## Goals / Non-Goals

**Goals:** fewer findings by hand on a real project, with no wrong value.

**Non-Goals:** rewriting SQL held in a Jinja string. A real Snowflake account.

## Decisions

### QUALIFY becomes a subquery only in the simple case
`select ... from ... qualify f() over (...) = 1`, alone in its SELECT, without `*`:

    select a, b from (select a, b, row_number() over (...) as _rn from t) q where _rn = 1

Anything else (`select *`, `distinct`, an alias used in the condition) stays manual.

### Answered on 2026-12-24
1. **Towards BigQuery**: the five directions are executed. The rule of the other pairs then applies: a
   function never executed is reported. Ask before each run.
2. **From BigQuery**: stays in `raise-automatic-rate`.
3. **The reference project**: the shapes of `dbt_fuel_project` go into `examples/fuel`, without its data
   or its names.
4. **A floor on a real project**: 95 % per target, as on the cases. It is counted by expression, so that
   both rates compare. SQL in Jinja strings, incremental strategies and unreadable files are
   published next to it: the project decides of them, not the tool.
5. **QUALIFY**: the simple case is rewritten, once executed on Postgres and Trino.

6. **95 % is a product promise**, so it says what it covers: between the directions listed as proven, with
   the types of the catalog, at least 95 % of the SQL expressions of the reference project and of the
   cases need nothing by hand, and the rest is reported. A direction under 95 % isn't listed. For
   another project the tool doesn't promise a rate, it measures it before anything is written.

A finding never leaves the count by being hidden: what is no longer reported has to be proven right.

## Risks / Trade-offs

- [A subquery changes the columns of a `select *`] → that case stays manual.
- [Fitting the tool to one project] → a rule is added for a shape, never for a name.
