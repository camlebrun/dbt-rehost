## Why

This project is moving from a single-project script to a governed, publicly-installable package with real external consumers. Governance needs to be CI-enforced, not documentation-only, from early on — not bolted on after the architecture work is done.

## What Changes

- CI runs, and blocks merge on failure of: lint, type-check, `bandit` (security static analysis), secret scanning (`gitleaks`), `pip-audit` (dependency vulnerability check), and the test suite (with a minimum coverage gate).
- PRs are required to reference a linked OpenSpec change; commit messages are checked against conventional-commits format (`commitlint`) in CI.
- A `CODEOWNERS` file requires review before merge; branch protection on `main` (required reviews + required status checks) is enabled once the CI checks it references exist — not before, since a protection rule requiring a nonexistent check blocks all merges.
- A `vX.Y.Z` git tag (with optional `-rc.N`/`-beta.N` pre-release suffixes) pushed to `main` triggers a workflow that builds the package, publishes it to PyPI, and generates a changelog from conventional commits.
- `CONTRIBUTING.md` documents the OpenSpec-first workflow (propose → apply) as the required process for non-trivial changes.

## Capabilities

### New Capabilities
- `governance-ci`: CI-enforced quality gates, PR/commit governance, and semver release automation.

## Impact

- New repo-level artifacts: GitHub Actions workflows, PR template, `CODEOWNERS`, `CONTRIBUTING.md`.
- Layered in progressively alongside the `dialect-config`/`type-function-probing`/`pattern-detection`/`rewrite-strategies`/`rule-registry` changes — not blocking them, since branch protection can't reference checks that don't exist yet.
