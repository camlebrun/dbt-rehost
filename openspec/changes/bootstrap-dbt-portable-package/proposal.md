## Why

The current tool (`scripts/cross_database_portability`) works, but it is a v0 script hardcoded around one project's needs: BigQuery as the only possible source dialect (detection is regex matched against BigQuery lexical quirks), DuckDB as the only possible target (fix templates emit the literal strings `'bigquery'`/`'duckdb'`), and this repo's own project/profile names baked into constants. It cannot be `pip install`ed and used against another dbt project, and it cannot support a source dialect other than BigQuery (e.g. Snowflake→Trino) without rewriting every rule. We now need it to work for any dbt-supported SQL engine migrating to, or coexisting with, any other — starting with a verified core of BigQuery, Snowflake, Trino, Postgres, and DuckDB — and to ship as a real, governed, pip-installable package: `dbt-portable`.

## What Changes

- **BREAKING**: the CLI moves from `python -m scripts.cross_database_portability` to an installed `dbt-portable` console script with a materially different command surface (see `cli-packaging` below). No backward-compatible shim is provided — this is a full rearchitecture, not an incremental patch.
- Detection stops being BigQuery-specific regex and becomes dialect-aware (sqlglot AST-based), so any sqlglot-supported source dialect can be scanned.
- Fix/rewrite output stops hardcoding the literal strings `bigquery`/`duckdb` and instead parametrizes on whatever source/target dialects are configured, exposed as two explicit modes: `migrate` (one-way cutover) and `coexist` (N-dialect ternary maintenance) — today these are conflated into a single undiscoverable `--hybrid`/`--no-hybrid` flag on `fix`.
- Every abstract type/function mapping stays resolved by compiling (never hand-typed), per the existing ADR, but the resolution mechanism is generalized to an arbitrary dialect and, for Trino specifically, an arbitrary connector (Iceberg/Hive/...) — the current cache key (dialect + adapter version) is insufficient for that.
- A formal, documented arbitration procedure decides, for every non-portable expression found: dbt cross-database macro (verified via compiled output showing the adapter-dispatched macro, not just a clean exit code) → sqlglot transpile (with mandatory Jinja-masking) → manual hardcode (last resort, empirically verified via `dbt show`/`dbt run` when the question is a runtime value, not just syntax).
- Every `Finding` carries an explicit confidence tier (`run-verified` / `compile-verified` / `sqlglot-unverified`) instead of a single ambiguous `support` string — this makes "compiles" and "semantically correct" distinguishable, which the current tool's own history shows is not the same thing (the `type_float()` precision bug only surfaced under real execution).
- `analyze` gains a new detection category: incremental materialization strategies (`incremental_strategy: merge|insert_overwrite|microbatch|...`) that are not guaranteed portable across the configured dialects — today the tool is silent on this entirely; it only looks at SQL/YAML type and function syntax.
- The project/profile/connector the tool operates against becomes fully configurable (`--project-dir`, resolved profile, per-dialect connector), replacing the hardcoded `PROFILE_NAME`/`REPO_ROOT` constants — this is what makes the package usable in any dbt project, not just this one.
- The repo adopts governance-by-design: PR template requiring a linked OpenSpec change, CI-enforced conventional commits, CODEOWNERS, and a CI pipeline covering lint, type-check, security (bandit, secret scanning, `pip-audit`), and tests — merges to `main` are blocked on these, not just encouraged to follow them.
- Custom dbt macros shipped by this project (for gaps neither a dbt-core macro nor sqlglot can safely cover) are explicitly deferred: **if** a real gap is found, it ships as a separate, versioned dbt package (git-installable via `packages.yml`), never as generated files copy-pasted into a user's `macros/` directory. No such package is created by this change.

## Capabilities

### New Capabilities
- `dialect-config`: resolves project root, dbt profile, target dialects, and per-dialect connector (e.g. Trino catalog) from user-supplied configuration/CLI flags instead of hardcoded constants; makes the tool usable in any dbt project.
- `pattern-detection`: dialect-aware, sqlglot-AST-based detection of non-portable SQL/YAML for an arbitrary source dialect, including Jinja-masking before any sqlglot pass and incremental-strategy portability warnings.
- `rewrite-strategies`: explicit `migrate` (one-way cutover) and `coexist` (N-dialect ternary) rewrite modes, decoupled from detection, applying the macro→sqlglot→hardcode arbitration procedure and producing dialect-parametrized output (no hardcoded dialect literals in templates).
- `type-function-probing`: generalizes the existing `TypeProber`/`FunctionProber` to arbitrary dialects and connectors, with an enriched cache key and unconditional `--no-populate-cache`.
- `cli-packaging`: turns the tool into an installable `dbt-portable` pip package with a governed repo (CI, branch protection, semver release automation) and an expanded command surface (`init`, `doctor`, `analyze`, `migrate`, `coexist`, `verify`, `probe`, `dialects list`, `rules list`, `diff --out`).
- `rule-registry`: public API to register custom detection/rewrite rules without forking the package.

### Modified Capabilities
- None — this repo has no prior OpenSpec-tracked capabilities; the existing v0 script is being replaced wholesale, not incrementally amended.

## Impact

- All code under this repo's root (`cli.py`, `constants.py`, `rules.py`, `rules_base.py`, `scanner.py`, `contract_consistency.py`, `probe_base.py`, `type_probe.py`, `function_probe.py`, `text_helpers.py`, `findings.py`, `report.py`) is restructured into an installable `dbt_portable` package.
- New runtime dependency: `sqlglot` becomes central (not a fallback-only import); `dbt-core` becomes an optional extra rather than an assumed environment.
- New repo-level artifacts: `pyproject.toml`, GitHub Actions workflows, pre-commit config, `CODEOWNERS`, PR/issue templates, `LICENSE`, `CONTRIBUTING.md`.
- No change to `dbt_fuel_project` itself in this change — that project keeps using the v0 script's output as-is until a future change migrates it onto the new package.
