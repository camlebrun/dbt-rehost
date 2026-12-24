# dbt-portable

How the tool chooses a rewrite: `docs/arbitration.md`. How to contribute, test and release:
`CONTRIBUTING.md`. This file only adds what those two don't say.

## OpenSpec workflow

The 8 sections of the original rearchitecture are merged. What the tool must do is in
`openspec/specs/`, finished changes are in `openspec/changes/archive/`.

One change is still open: `governance-ci`, for task 1.7 (branch protection on `main`).
GitHub refuses it on a private repository with the current plan. Don't work around it: ask.

New work starts with its own change (`/opsx:propose`), on its own branch and PR, from an
up-to-date `main`. The task list of a change is the source of truth for what's done.

## Commits and PRs

Conventional Commits, enforced by `commitlint` in CI (`commitlint.config.mjs`). The release
notes are generated from them.

- Scope = the capability, e.g. `rule-registry`, `rewrite-strategies`, `governance`, `docs`.
- `merge` is only for the merge commit landing a PR into `main`, e.g.
  `merge(dialect-config): replace hardcoded profile constants (#4)`.
- A PR description names its change: `OpenSpec change: <name>`, or `none (reason)`.

## Rules that protect users' data

- Never add a rewrite that compiles but may return another value. A hand-written one
  (`dbt_portable/dialects/`) needs its cases executed by `conformance/run.py`, and
  `evidence.json` is never edited by hand.
- Don't guess whether a dialect can be executed, or which Trino connector to use: ask.
- A new built-in rule is one entry in `builtin_rules.py`, so that `rules list` shows it.
- No macro files written into a user's project (`docs/custom-macros.md`).

## Tests

The `dbt` first on `PATH` must be v1 with the adapters (`pip install -e ".[dev,adapters]"`).
dbt v2 rejects Postgres and Trino, and three tests then fail.

## Releases

Push a tag `vX.Y.Z` on `main`: the version comes from it, and `release.yml` does the rest.
The repository is private, so releases are GitHub Releases, not PyPI.
