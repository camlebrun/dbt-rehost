## ADDED Requirements

### Requirement: CI enforces quality gates on every pull request
The repository's CI SHALL run, and block merge on failure of: lint, type-check, `bandit` (security static analysis), secret scanning, `pip-audit` (dependency vulnerability check), and the test suite.

#### Scenario: A PR with a lint failure cannot merge
- **WHEN** a pull request fails the lint check
- **THEN** the PR cannot be merged, regardless of other check results

### Requirement: Governance is enforced structurally, not documented only
Pull requests SHALL be required to reference a linked OpenSpec change; commit messages SHALL be checked against a conventional-commits format in CI; a `CODEOWNERS` file SHALL name the code's owner; branch protection on `main` (required status checks, no required review) SHALL be enabled once the CI checks it references exist.

#### Scenario: PR without a linked change is flagged
- **WHEN** a pull request does not reference an OpenSpec change
- **THEN** CI flags this and the PR template makes the missing field visible to reviewers

### Requirement: Releases are semver git tags that trigger automated publishing
A tag matching `vX.Y.Z` (with optional `-rc.N`/`-beta.N` pre-release suffixes) pushed to `main` SHALL trigger a workflow that builds the package, publishes it as a GitHub Release with the wheel and sdist attached, and generates a changelog from conventional commits.

#### Scenario: Tag push publishes a GitHub Release
- **WHEN** a maintainer pushes tag `v0.1.0` on `main`
- **THEN** the release workflow builds `dbt-portable` 0.1.0 and publishes it as a GitHub Release without manual upload steps
