# The 95 % promise

With `migrate`, in 30 directions, at least 95 % of the cases measured need nothing by hand, and give the same values. The rest is
reported, with the reason. The rates of each direction are in the [README](../README.md#the-95--promise).

## What is counted

| Direction | Unit | Right means |
|---|---|---|
| From BigQuery to the five engines | a function of `conformance/cases.yml` | every one of its cases gave BigQuery's values |
| From the five engines to BigQuery | the same cases as between them, executed on a real project | it gave the source's values |
| Between the five engines | a case: the SQL this tool writes, then the SQL people write (`conformance/natural.yml`) | it gave the source's values |

A case is not right when it is left by hand, refused by the target, or gives another value. The last one is never accepted, whatever
the rate is.

## What it doesn't say

- **It is not a rate for your project.** Yours may use other functions. `analyze` and `migrate --report` give its own share.
- Between the five engines, it needs the [types of the columns](../README.md#types-of-the-columns). Without them, more is left to you.
- Snowflake is an emulator, never a real account.
- `coexist` is not covered. Towards BigQuery, no complete project was built.

## To stay above 95 % on your project

1. Build your models on the source, then run `dbt-portable types`: it settles most of what depends on a type.
2. Run `migrate --dry-run --report report.md`, and read what is left by hand first.
3. For a function that comes back often, [register a strategy](../README.md#add-your-own-rules): it is applied everywhere.
4. Run your dbt tests on both sides. The tool never compares your data.

## To keep the promise in this repository

1. A function without a case is reported. To have it written, add its case, with a NULL next to a value and the edges where engines
   differ.
2. If the macro and sqlglot are both wrong, write a rule in `dbt_portable/dialects/`.
3. Run the campaigns, in the order given in [CONTRIBUTING.md](../CONTRIBUTING.md#add-a-function-or-a-dialect).
4. Under 95 %, prove another function. Never remove a case, and never accept a value that differs.

Tests fail when a direction goes under 95 %, when a value is wrong, when a rule changed since it was executed, or when the README
doesn't give the rates measured. `sqlglot` is fixed to the version measured: another one writes other SQL.

The queries under `edges` in `conformance/natural.yml` are not part of the rates: their values are on the edge of a
rounding, chosen to fail. Their rule is stricter: each gives the source's values, or the report says to check it.
