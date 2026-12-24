## Context

`compile_probe` writes a model in `models/`, runs `dbt compile --select` on it and reads the result. `--select` doesn't
limit the parsing: dbt reads the whole project before it compiles one model.

Everything the tool compiles there is its own SQL and calls to `dbt.*` or `adapter.*`. It never needs a model, a source
or a seed. It does need the macros of the project: a project may replace one of dbt's, and the result must be the same.

## Goals / Non-Goals

**Goals:** a report whatever the state of the project on the target. The same SQL as today when it could be read.

**Non-Goals:** converting the macros that refuse a target. Reading a project dbt can't read on its *source*.

## Decisions

### A temporary project, with the user's macros

| Taken from the user's project | Left out |
|---|---|
| `name`, `profile`, `vars` | models, sources, seeds, snapshots, tests |
| `macro-paths`, as absolute paths | hooks, `flags`, `require-dbt-version` |
| the folder where `profiles.yml` was found | installed packages, see below |

A macro is only run when it is called, so one that refuses the target no longer stops anything.

Tried on 2026-12-24 (a prototype, outside the repository):

- With the macros of `dbt_fuel_project`, a probe compiles on Postgres, ClickHouse, Snowflake, Trino and DuckDB, in 2.2 to
  2.5 s. On Trino, the only target that works today, the SQL is the same as inside the project.
- With a project that defines `postgres__type_string`, the probe gives that version, `vars` included.

| Alternative | Why not |
|---|---|
| Keep the project, and go on without checking when dbt fails | rewrites would be written without the compilation that accepts them |
| An empty project, without the macros | a macro replaced by the user would be ignored in silence |
| Copy the project without the models that fail | dbt gives one error at a time, and each try takes seconds |

### Packages are left out, except when they can change dbt's macros
dbt refuses a project whose packages aren't the declared ones, and declaring them parses their models, which may refuse
the target too. A package only replaces a macro of dbt when `dispatch` in `dbt_project.yml` says so for `dbt`. In that
case, and only then, the packages are kept: the SQL stays right, and a refusal still stops the command, with dbt's message.

### Then, does dbt read the converted project?
After the rewrites, `dbt parse --target <target>` runs on the converted text, in a temporary folder of links to the
user's files, where the changed ones are replaced. So the answer is the same with `--dry-run` and `--yes`, and what the
migration itself fixes isn't reported.

- dbt stops at its first error, and the report says that there may be others.
- It isn't a finding: it doesn't count in the automatic rate, which is about expressions. It has its own section, before
  the lines to do by hand, and its own field in the JSON.
- The exit code doesn't change: the migration was done.
- `analyze` doesn't do it: it doesn't convert, so it could only speak of the source.

### The `database` of a source
The rule writes `{{ target.database | default('') }}` instead of `{{ target.database }}`. Tried with `dbt compile`:
ClickHouse gives `` `s`.`t` `` and Postgres `"x"."s"."t"`, the same as without the line. It is one text for every target,
so no table per dialect. A line already written by the tool before gets the same `default('')`.

### Arbitration and confidence
Nothing changes: macro, then sqlglot, then a hand-written rewrite. What was `compile-verified` stays so, since the macros
and the adapter are the same. No table per pair.

## Risks / Trade-offs

- [Another SQL than inside the project] → a test compares both ways, with a replaced macro, a `var`, and `dispatch`.
- [A `profiles.yml` with relative paths] → a probe never connects. The parse doesn't either.
- [Links aren't allowed, on Windows] → the files are copied instead.
- [A syntax error in a macro still stops everything] → it does on the source as well. The message is dbt's.
