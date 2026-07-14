## 1. Packaging walking skeleton (cli-packaging, minimal slice)

- [x] 1.1 Restructure repo root files into a `dbt_portable/` package directory (move, don't rewrite logic yet)
- [x] 1.2 Write a minimal `pyproject.toml` (build backend `hatchling`, package metadata, `dbt-portable` console-script entry point pointing at `dbt_portable.cli:main`)
- [x] 1.3 Declare `sqlglot`, `pyyaml`, `rich` as runtime dependencies; declare `dbt-core` under an optional `[dbt]` extra
- [x] 1.4 Verify `pip install -e .` succeeds in a clean virtualenv and `dbt-portable --version` runs
- [x] 1.5 Add `LICENSE` and a minimal `README.md` describing the package's purpose (not the full coverage inventory yet — that migrates later)

## 2. dialect-config

- [ ] 2.1 Replace `PROFILE_NAME`/`REPO_ROOT`/`PROFILES_PATH` constants with a `--project-dir` global CLI option (default: cwd)
- [ ] 2.2 Implement `dbt_project.yml`/`profiles.yml` discovery relative to the resolved project directory
- [ ] 2.3 Keep dialect → profile-output resolution by matching `type:`, not by assuming the output name equals the dialect string
- [ ] 2.4 Add an explicit, required `connector` config field for dialect `trino` (e.g. `iceberg`, `hive`); fail fast with a clear error if trino is requested without one
- [ ] 2.5 Confirm the dialect registry does not special-case or reject dialects outside {bigquery, snowflake, trino, duckdb, postgres}

## 3. type-function-probing generalization

- [ ] 3.1 Extend the `Prober` cache key to `(dialect, adapter_package_version, connector)`, `connector` optional and only meaningful for trino
- [ ] 3.2 Confirm `--no-populate-cache` is passed unconditionally in `compile_probe()` for every dialect (already true for the source v0 tool — carry the behavior forward, add a regression test)
- [ ] 3.3 Add a `confidence` field (`run-verified` / `compile-verified`) to cached probe entries, defaulting to `compile-verified` unless a real-execution check has been recorded
- [ ] 3.4 Confirm `CAST_TYPE_CANDIDATES`-style abstract-type indexing generalizes cleanly to 5 dialects with no pairwise entries introduced
- [ ] 3.5 **[blocked on maintainer input, see design.md Open Questions]** Enumerate which of {bigquery, snowflake, trino, duckdb, postgres} have real run-verifiable access today, and which Trino connector to probe against; scope run-verified vs. compile-only-accepted tasks accordingly

## 4. pattern-detection rewrite

- [ ] 4.1 Implement Jinja-block masking/unmasking helper (`{{ }}`/`{% %}` → placeholder identifiers → restore), reusable by any sqlglot-based rule
- [ ] 4.2 Replace BigQuery-lexical-quirk regex rules with `sqlglot`-AST-based detection, parametrized on `--dialect-input`
- [ ] 4.3 Introduce the `Finding.confidence` field (`run-verified` / `compile-verified` / `sqlglot-unverified`), replacing the current single `support` string's overloaded meaning
- [ ] 4.4 Port the existing idempotency guard (already-fixed detection) to the new detection layer, generalized beyond the current 150-char lookbehind marker approach if needed
- [ ] 4.5 Add incremental-materialization-strategy detection: scan `materialized`/`incremental_strategy` config and emit a distinct warning-level finding when the configured strategy isn't guaranteed portable across configured dialects
- [ ] 4.6 Port the existing Jinja-comment-block exclusion (don't match inside `{# ... #}`) to the new detection layer

## 5. rewrite-strategies

- [ ] 5.1 Implement the macro-resolution step: verify via compiled output which adapter-dispatched macro implementation (`<adapter>__<macro>` vs. `default__<macro>`) was actually used, not just that Jinja rendered
- [ ] 5.2 Implement the sqlglot-transpile step, gated on masking (4.1) and on compiling+diffing both source and target dialects before accepting the result
- [ ] 5.3 Implement the manual-hardcode escape hatch, requiring an attached empirical verification record (`dbt show`/`dbt run` evidence) before a hardcoded expression can ship as auto-fixable
- [ ] 5.4 Implement `migrate` command: one-way cutover, no source-dialect conditional preserved
- [ ] 5.5 Implement `coexist` command: N-way dialect dispatch/ternary, verified idempotent on repeated runs
- [ ] 5.6 Remove the old `fix --hybrid/--no-hybrid` flag pairing in favor of the explicit `migrate`/`coexist` commands
- [ ] 5.7 Implement `verify` command: recompiles and diffs output across all configured dialects, non-zero exit on drift
- [ ] 5.8 Implement `diff --out <file>` command: persists a Markdown source-vs-fixed diff

## 6. rule-registry

- [ ] 6.1 Design and implement the public registration API for external detection rules and rewrite strategies
- [ ] 6.2 Enforce that a registered rule supplies a confidence-tier resolution strategy; reject registration otherwise
- [ ] 6.3 Implement `rules list` command, showing built-in and externally-registered rules together

## 7. Governance and CI (layered in progressively, not blocking 2-6)

- [ ] 7.1 Add GitHub Actions workflow: lint + type-check on every PR
- [ ] 7.2 Add `bandit`, secret scanning (e.g. `gitleaks`), and `pip-audit` to CI
- [ ] 7.3 Add pytest-based test suite with a minimum coverage gate in CI
- [ ] 7.4 Add `commitlint` (conventional commits) enforcement in CI
- [ ] 7.5 Add PR template requiring a linked OpenSpec change ID
- [ ] 7.6 Add `CODEOWNERS`
- [ ] 7.7 Enable branch protection on `main` (required reviews + required status checks) once 7.1-7.4's checks exist
- [ ] 7.8 Add release workflow: `vX.Y.Z` tag on `main` triggers build + PyPI publish + changelog generation from conventional commits
- [ ] 7.9 Add `CONTRIBUTING.md` documenting the OpenSpec-first workflow (propose → apply) as the required process for non-trivial changes

## 8. Documentation migration

- [ ] 8.1 Rewrite `README.md` for the new package (installation, quickstart, command reference) — drop the v0 coverage-inventory format, which described one project's specific findings, not a general package
- [ ] 8.2 Write a public-facing "arbitration procedure" doc (macro → sqlglot → hardcode) derived from `design.md`, for package users who need to understand why a given finding wasn't auto-fixed
- [ ] 8.3 Document the deferred custom-macros-package decision so a future contributor doesn't reintroduce copy-pasted macro generation
