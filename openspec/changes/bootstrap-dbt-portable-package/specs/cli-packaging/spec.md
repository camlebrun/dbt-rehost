## ADDED Requirements

### Requirement: The tool is installable via pip as `dbt-portable`
The system SHALL be packaged with a `pyproject.toml` exposing a console-script entry point (`dbt-portable`), installable via `pip install dbt-portable` (or `pip install -e .` locally), with `dbt-core` as an optional extra rather than a hard runtime dependency.

#### Scenario: Editable install works end-to-end
- **WHEN** a developer runs `pip install -e .` in the package repo
- **THEN** the `dbt-portable` command becomes available on PATH and `dbt-portable --version` succeeds

#### Scenario: sqlglot-only usage without dbt-core installed
- **WHEN** `dbt-core` is not installed and only detection (no probing) is requested
- **THEN** the relevant commands still function, since sqlglot-based detection does not require `dbt-core`

### Requirement: Global `--project-dir` option
Every subcommand SHALL accept a global `--project-dir` option (default: current working directory), consistent with `dbt`'s own CLI convention.

#### Scenario: Consistent option across all subcommands
- **WHEN** `--project-dir` is passed to any subcommand (`analyze`, `migrate`, `coexist`, `probe`, `doctor`, etc.)
- **THEN** that subcommand resolves the project root from the given path

### Requirement: Expanded command surface
The CLI SHALL provide, at minimum: `init` (scaffold project configuration), `doctor` (validate environment — adapters installed, profiles resolvable), `analyze`, `migrate`, `coexist`, `verify` (recompile and diff across all configured dialects, non-zero exit on drift, CI-friendly), `probe` (unifying type and function probing), `dialects list`, `rules list`, and `diff --out <file>` (persist a Markdown source-vs-fixed diff).

#### Scenario: verify is CI-usable
- **WHEN** `dbt-portable verify` is run in a CI job against all configured dialects
- **THEN** it exits non-zero if any configured dialect's compiled output has drifted from the last verified state, and zero otherwise

#### Scenario: diff produces a persisted artifact
- **WHEN** `dbt-portable diff --out report.md` is run
- **THEN** a Markdown file is written containing the source-vs-fixed diff, not only a console-rendered diff

### Requirement: CI enforces quality gates on every pull request
The repository's CI SHALL run, and block merge on failure of: lint, type-check, `bandit` (security static analysis), secret scanning, `pip-audit` (dependency vulnerability check), and the test suite.

#### Scenario: A PR with a lint failure cannot merge
- **WHEN** a pull request fails the lint check
- **THEN** the PR cannot be merged, regardless of other check results

### Requirement: Governance is enforced structurally, not documented only
Pull requests SHALL be required to reference a linked OpenSpec change; commit messages SHALL be checked against a conventional-commits format in CI; a `CODEOWNERS` file SHALL require review before merge; branch protection on `main` (required reviews + required status checks) SHALL be enabled once the CI checks it references exist.

#### Scenario: PR without a linked change is flagged
- **WHEN** a pull request does not reference an OpenSpec change
- **THEN** CI flags this and the PR template makes the missing field visible to reviewers

### Requirement: Releases are semver git tags that trigger automated publishing
A tag matching `vX.Y.Z` (with optional `-rc.N`/`-beta.N` pre-release suffixes) pushed to `main` SHALL trigger a workflow that builds the package, publishes it to PyPI, and generates a changelog from conventional commits.

#### Scenario: Tag push publishes to PyPI
- **WHEN** a maintainer pushes tag `v0.1.0` on `main`
- **THEN** the release workflow builds and publishes `dbt-portable` 0.1.0 to PyPI without manual upload steps

### Requirement: Custom macro distribution is out of scope for this package
The system SHALL NOT generate dbt macro files intended to be copied into a user's `macros/` directory. If custom macros are ever required, they SHALL be distributed as a separate, versioned dbt package installed via `packages.yml`/`dbt deps`.

#### Scenario: No macro-file generation command exists
- **WHEN** a user inspects the CLI's command list
- **THEN** there is no command that writes generated `.sql` macro files into their project's `macros/` directory
