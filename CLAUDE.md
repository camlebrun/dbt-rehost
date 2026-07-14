# dbt-portable

## OpenSpec workflow

This repo is mid-rearchitecture under the OpenSpec change
`bootstrap-dbt-portable-package` (`openspec/changes/bootstrap-dbt-portable-package/`).
Resume work with:

```
/opsx:apply bootstrap-dbt-portable-package
```

`tasks.md` in that change directory is the source of truth for what's done.

## Branching convention for this change

**One branch + one PR per capability/section, never one big-bang branch.**
This is a direct requirement from the change's own `design.md` (Rollback
plan): "every capability lands as its own reviewed PR against a protected
`main`; no single big-bang cutover."

Branch naming: `feat/<section-slug>` (e.g. `feat/dialect-config`), each one
branched from `main` **after** the previous section's PR is merged (later
sections depend on earlier ones' package layout/config, so they can't be
branched from `main` until that layout actually exists there).

## Commit / PR message convention

**Conventional Commits** (`<type>(<scope>): <description>`, e.g.
`feat(dialect-config): resolve profile via --project-dir`) — this is required
ahead of time because CI will enforce it via `commitlint` once task 7.4
lands, and the release-automation changelog (Decision 9) is generated from
these messages. Types: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`,
`ci`, `merge`. Scope = the section/capability slug (`cli-packaging`,
`dialect-config`, `type-function-probing`, `pattern-detection`,
`rewrite-strategies`, `rule-registry`, `governance`, `docs`).

`merge` is reserved for the merge commit landing a per-capability PR into
`main` (e.g. `merge(dialect-config): replace hardcoded profile constants
(2/8) (#4)`) — never used for a regular feature/fix commit, which always
uses `feat`/`fix`/etc. instead.

PR titles follow the same convention and must reference the section number,
e.g. `feat(dialect-config): replace hardcoded profile constants (2/8)` — per
`design.md`'s governance decision, every PR also links the OpenSpec change
(`bootstrap-dbt-portable-package`) in its description.

## Section order (from design.md's Migration Plan)

1. `cli-packaging` (minimal walking skeleton) — **done**, merged via PR #2,
   tagged `v0.1.0`.
2. `dialect-config` — replaces hardcoded `PROFILE_NAME`/`REPO_ROOT`/
   `PROFILES_PATH` with `--project-dir` + data-driven profile resolution.
3. `type-function-probing` (generalize `Prober` cache key/confidence tiers)
4. `pattern-detection` (sqlglot-AST rewrite; largest piece of work)
5. `rewrite-strategies` (`migrate`/`coexist` split)
6. `rule-registry` (public extension API)
7. Governance/CI (CI gates, CODEOWNERS, branch protection, release
   automation) — layered in progressively alongside 2-5, not blocking them
8. Documentation migration (final README, arbitration-procedure doc)

Task 3.5 is explicitly blocked on maintainer input (see `design.md` Open
Questions) — don't guess dialect run-verifiable access or Trino connector
choice; ask.

## Releases

Tag `vX.Y.Z` on `main` (see `design.md` Decision 9). Repo is currently
private; releases are distributed as a GitHub Release with the built
wheel/sdist attached (`pip install git+https://github.com/camlebrun/dbt-portable.git@vX.Y.Z`),
not via public PyPI — GitHub Packages does not support a PyPI-style Python
registry, so a GitHub Release with attached build artifacts is the closest
private-compatible equivalent.
