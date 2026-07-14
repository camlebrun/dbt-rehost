## 1. dialect-config

- [ ] 1.1 Replace `PROFILE_NAME`/`REPO_ROOT`/`PROFILES_PATH` constants with a `--project-dir` global CLI option (default: cwd)
- [ ] 1.2 Implement `dbt_project.yml`/`profiles.yml` discovery relative to the resolved project directory
- [ ] 1.3 Keep dialect → profile-output resolution by matching `type:`, not by assuming the output name equals the dialect string
- [ ] 1.4 Add an explicit, required `connector` config field for dialect `trino` (e.g. `iceberg`, `hive`); fail fast with a clear error if trino is requested without one
- [ ] 1.5 Confirm the dialect registry does not special-case or reject dialects outside {bigquery, snowflake, trino, duckdb, postgres}
- [ ] 1.6 Implement `doctor` command: validate environment (adapters installed, profiles resolvable)
- [ ] 1.7 Implement `init` command: scaffold project configuration (dialects in scope, per-dialect connector)
- [ ] 1.8 Implement `dialects list` command: show dialects resolvable for the current `--project-dir`
