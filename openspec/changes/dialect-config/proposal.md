## Why

The tool's project/profile/connector resolution is hardcoded to one repo (`PROFILE_NAME = "dbt_fuel_project"`, `REPO_ROOT`/`PROFILES_PATH` constants). This is the reason it cannot yet run against any dbt project other than the one it was born in — before dialect-generalized detection or rewrite logic is worth building, the tool must be able to resolve *which* project, profile, and dialect it's operating against from configuration, not constants.

## What Changes

- `PROFILE_NAME`/`REPO_ROOT`/`PROFILES_PATH` constants are replaced by a global `--project-dir` CLI option (default: cwd), with `dbt_project.yml`/`profiles.yml` discovered relative to it.
- Dialect → profile-output resolution matches on `type:`, never on the assumption that a profile output's name equals its dialect.
- Trino gains an explicit, required `connector` config field (e.g. `iceberg`, `hive`) — the tool refuses to probe/generate Trino output without one, rather than silently assuming a connector.
- The dialect registry stays open: any dialect supported by both `sqlglot` and the user's installed dbt adapter is usable, not just the five initially-verified ones.
- New commands `doctor` (environment/profile sanity check), `init` (scaffold config), and `dialects list` (show dialects resolvable for the current project) round out project-level CLI surface.

## Capabilities

### New Capabilities
- `dialect-config`: resolves project root, dbt profile, target dialects, and per-dialect connector from user-supplied configuration/CLI flags instead of hardcoded constants; makes the tool usable in any dbt project.

## Impact

- `probe_base.py`'s `PROFILES_PATH`/`PROFILE_NAME` module-level constants are removed in favor of resolution threaded from a CLI-level `--project-dir`.
- Unblocks every later change (`type-function-probing`, `pattern-detection`, `rewrite-strategies`) from being tested against more than one project/dialect pair.
