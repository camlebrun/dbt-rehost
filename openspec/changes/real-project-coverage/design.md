## Context

A rate on our cases says that what we know is right. It doesn't say how much of a real project we
know. Four families of wrong values were found on 2026-12-24 outside the first cases, by looking elsewhere.

## Goals / Non-Goals

**Goals:** fewer findings by hand on a real project, with no wrong value.

**Non-Goals:** rewriting SQL held in a Jinja string. A real Snowflake account.

## Decisions

### Answered on 2026-12-24
1. **Towards BigQuery**: the five directions are executed. The rule of the other pairs then applies: a
   function never executed is reported. Ask before each run.
2. **From BigQuery**: the rules stay in `raise-automatic-rate`, the rate on the project is measured here (see 8).
3. **The reference project**: the shapes of `dbt_fuel_project` go into `examples/fuel`, without its data
   or its names.
4. **A floor on a real project**: 95 % per target, as on the cases. It is counted by expression, so that
   both rates compare. SQL in Jinja strings, incremental strategies and unreadable files are
   published next to it: the project decides of them, not the tool.
5. **QUALIFY**: the simple case is rewritten, once executed on Postgres and Trino. See `rewrite-qualify`.

6. **95 % is a product promise**, so it says what it covers: between the directions listed as proven, with
   the types of the catalog, at least 95 % of the SQL expressions of the reference project and of the
   cases need nothing by hand, and the rest is reported. A direction under 95 % isn't listed. For
   another project the tool doesn't promise a rate, it measures it before anything is written.

7. **The promise is for `migrate`**. `coexist` may be under 95 %, never with a wrong value.
8. **The project is written in BigQuery**: `examples/fuel`. It proves the five directions from BigQuery. The
   others, towards BigQuery included, are proven by the cases only, and the README says so.
9. **BigQuery as a target** joins the promise once its five directions are executed. The promise is
   published without it first.
10. **QUALIFY** has its own change, `rewrite-qualify`. The measure of section 3 doesn't wait for it.

A finding never leaves the count by being hidden: what is no longer reported has to be proven right.

## Risks / Trade-offs

- [Fitting the tool to one project] → a rule is added for a shape, never for a name.
