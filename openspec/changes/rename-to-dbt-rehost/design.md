## Context

About 75 tracked files use the old name. `v0.1.0` to `v2.0.3` are tagged here. `my-project` is in `dbt_portable/rules.py` since the first import, `my-bucket` in an archived proposal.

## Goals / Non-Goals

**Goals:** one name everywhere it can be seen; a private copy ready to be reviewed, released as `v1.0.0`.
**Non-Goals:** publishing, PyPI, Starlight documentation, branch protection, any change of behaviour.

## Decisions

- **Rename first, here, in one PR; copy afterwards.** CI checks the rename before the history is rewritten.
- **`git mv` and a textual substitution** of `dbt-portable`, `dbt_portable`, `DBT_PORTABLE`, `_dbt_portable`. `openspec/changes/archive/` is history and is not edited. `openspec/specs/` only changes through the deltas.
- **Files written by the `conformance/` scripts are never edited by hand.** If `tests/test_pairs.py` fails after the rename, the campaigns run again (BigQuery only after asking).
- **`git filter-repo` on a fresh clone**, `main` only: `--replace-text` and `--replace-message` for the two names (`my-project`, `my-bucket`), every tag dropped. Never on this working copy.
- **`v1.0.0` without the old tags**, so the version (`hatch-vcs`) and the notes (`git-cliff --latest`) start there. The notes list the whole history.
- **Scan before the push:** `gitleaks` on all commits, and a search for the two names.

## Risks / Trade-offs

- A rewritten history has other commit ids, so ids quoted in docs and messages no longer resolve → accepted.
- `v1.0.0` already exists here with another content → the two repositories are distinct; the old one stays private.
- A missed occurrence → a final search for the old name outside the archive must be empty.

## Open Questions

- 103 commits carry a personal email address. Rewrite it to the GitHub noreply address in the copy (`--mailmap`)? Recommended, and only cheap before the repository is public.
