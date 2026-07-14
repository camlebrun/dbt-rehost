## Why

The current tool (`scripts/cross_database_portability`) is a single-file script that can't be `pip install`ed or used against another dbt project. Before any dialect-generalization work can happen, it needs to exist as a real installable package: `dbt-portable`.

## What Changes

- The repo root's loose modules (`cli.py`, `constants.py`, `rules.py`, etc.) move into an installable `dbt_portable/` package.
- A `pyproject.toml` (hatchling backend) exposes a `dbt-portable` console-script entry point.
- `sqlglot`, `pyyaml`, `rich` become declared runtime dependencies; `dbt-core` becomes an optional `[dbt]` extra rather than an assumed environment — detection-only usage should not require a dbt installation.

## Capabilities

### New Capabilities
- `cli-packaging`: the tool is pip-installable as `dbt-portable`, with `dbt-core` optional.

## Impact

- All existing code is moved (not rewritten) into `dbt_portable/`; import paths change accordingly.
- New repo-level artifacts: `pyproject.toml`, `LICENSE`, a trimmed `README.md`.
- This is the first slice of the larger dbt-portable rearchitecture (originally proposed as a single bundled change, `bootstrap-dbt-portable-package`, now split into one OpenSpec change per capability so each can be reviewed and archived independently — see that change's git history for the original combined proposal/design).
