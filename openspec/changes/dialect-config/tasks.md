## 1. dialect-config

- [x] 1.1 Replace `PROFILE_NAME`/`REPO_ROOT`/`PROFILES_PATH` constants with a `--project-dir` global CLI option (default: cwd)
- [x] 1.2 Implement `dbt_project.yml`/`profiles.yml` discovery relative to the resolved project directory
- [x] 1.3 Keep dialect → profile-output resolution by matching `type:`, not by assuming the output name equals the dialect string
- [x] 1.4 Add an explicit, required `connector` config field for dialect `trino` (e.g. `iceberg`, `hive`); fail fast with a clear error if trino is requested without one
- [x] 1.5 Confirm the dialect registry does not special-case or reject dialects outside {bigquery, snowflake, trino, duckdb, postgres}
- [x] 1.6 Implement `doctor` command: validate environment (adapters installed, profiles resolvable)
- [x] 1.7 Implement `init` command: scaffold project configuration (dialects in scope, per-dialect connector)
- [x] 1.8 Implement `dialects list` command: show dialects resolvable for the current `--project-dir`
- [x] 1.9 Add a pytest test suite covering `project.py` resolution, the `--project-dir` argparse fix, and the `doctor`/`init`/`dialects list` commands (89% overall repo coverage, ≥80% gate) — landed on this branch/PR alongside the feature; the GitHub Actions wiring for lint/type-check/security/coverage-in-CI itself is tracked separately under `governance-ci` (tasks 1.1-1.3), not repeated here.
