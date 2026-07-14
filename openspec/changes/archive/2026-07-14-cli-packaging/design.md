## Context

The tool started as `scripts/cross_database_portability.py`, written against exactly one real project. It cannot be installed or reused elsewhere. This change is deliberately the smallest possible slice — packaging mechanics only, no logic rewrite — so that packaging risk (build backend, entry point, dependency declarations) is de-risked before the deeper dialect-generalization work (see the `dialect-config`, `type-function-probing`, `pattern-detection`, `rewrite-strategies`, `rule-registry`, and `governance-ci` changes) begins.

## Goals / Non-Goals

**Goals:**
- `pip install -e .` works end-to-end; `dbt-portable --version`/`--help` run.
- `dbt-core` is optional — sqlglot-only usage (no probing) must not require it.

**Non-Goals:**
- Any change to detection/rewrite logic, project/profile configuration, or the CLI's command surface beyond what already exists. Those are separate, later changes.

## Decisions

**1. Move first, generalize later.** Every module is relocated into `dbt_portable/` with import paths updated, but no logic changes — the hardcoded `PROFILE_NAME`/`REPO_ROOT` constants, BigQuery-only detection, etc. are carried forward as-is. Generalizing them is the `dialect-config`/`pattern-detection` changes' job, not this one's.

## Risks / Trade-offs

- [Risk] A hasty packaging step could silently break path resolution (e.g. `REPO_ROOT` computed relative to the wrong directory depth after the move). → Mitigation: verified directly — `dbt_portable.constants.REPO_ROOT` and cache paths resolve correctly and the cached JSON files are found on disk post-move.

## Migration Plan

One-shot: move files, add `pyproject.toml`, verify install. No incremental sub-steps needed at this granularity.
