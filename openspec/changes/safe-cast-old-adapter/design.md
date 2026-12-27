## Context

A macro is written if it works with the installed adapter **or** was executed in a campaign. The second half is needed for
macros that `sqlglot` can't judge, but it also overrides what is known to be wrong here.

## Decisions

- For `safe_cast` only, the installed rendering must pass `macro_works`, in both places that write a macro.
  Alternative: require `dbt-duckdb>=1.12`. Refused: it drops Python 3.10, and protects no other adapter.
- It is judged dialect by dialect (`Macro.broken`): in `coexist`, a `safe_cast` that is a cast on Postgres is still right in
  the DuckDB branch. Judging it for the whole run lost that branch on `examples/fuel`.
- The fallback is `sqlglot`'s `TRY_CAST`, already refused unless it stays a `TRY_CAST`. It is the SQL the 1.12.0 macro renders.

## Risks

- `cast`, `concat`, `dateadd` and `datediff` are still written on the strength of the execution alone. Their DuckDB macros
  don't differ between 1.11.1 and 1.12.0. Other adapters' versions weren't compared.
