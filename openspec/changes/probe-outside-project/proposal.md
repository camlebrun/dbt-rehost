## Why

`migrate` writes nothing, not even a report, when dbt can't read the project on the target. To check its rewrites,
the tool compiles a temporary model **inside the user's project**, so dbt parses every model, source and package
first. One macro is enough to stop it. On `dbt_fuel_project`, our real project, on 2026-12-24:

| To | Today | What dbt refuses |
|---|---|---|
| Postgres, Snowflake | no report | a macro that refuses, on purpose, the engines it doesn't know |
| ClickHouse | no report | the same macro, then a source whose `database` is undefined there |
| Trino | 26 findings | nothing, the macro knows Trino |

This is when a report is needed most: at the start of a migration, the project isn't ready for the target.

It also writes in the user's project: a file in `models/`, and `target/` or an empty DuckDB file.

## What Changes

1. The probes compile in a temporary dbt project, with the macros of the user's project and none of its models.
2. `migrate` ends with its report in the cases above. Then it asks dbt to parse the converted project on the target,
   and the report gives dbt's first refusal: what to fix before `dbt build`.
3. The probes write nothing in the user's project any more.
4. A source with a `database` is converted to something dbt accepts on ClickHouse. Today the tool itself writes
   `{{ target.database }}`, which is undefined there, so dbt refuses the converted project.

No breaking change: same commands, same options. The JSON report gets one more field.

Not here: fixing the macro for the user, `analyze`, and `verify` and `types`, which need the real project.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `type-function-probing`: where the probes compile.
- `rewrite-strategies`: `migrate` says whether dbt reads the converted project on the target, and the `database` of a source.

## Impact

- `probe_base.py`, `rules.py` (the `database` of a source), `project.py` (where `profiles.yml` was found), `cli.py`, `audit.py`, `report.py`.
- `type_probe.py`, `function_probe.py` and `compile_check.py` only through `compile_probe`.
- One more dbt start per `migrate`, about 2 seconds on a project of 68 files.
