# Contributing

## OpenSpec first

Anything beyond a trivial fix starts as an OpenSpec change, before any code:

1. **Propose**: `/opsx:propose`, or `openspec new change <name>`. It writes the proposal,
   the design, the specs and the tasks in `openspec/changes/<name>/`.
2. **Apply**: `/opsx:apply <name>`. Tick each task in `tasks.md` as it is done.
3. **Archive** once merged: `/opsx:archive <name>`.

One branch and one PR per change, branched from an up-to-date `main`.

## Set up

Python 3.10 or later:

```
pip install -e ".[dev,adapters]"
```

`adapters` installs dbt v1 with the six dbt adapters. The `dbt` first on your `PATH` must be
that one: dbt v2 rejects Postgres and Trino. Without the adapters, the tests that need them
are skipped.

## Before you push

```
pytest -q --cov=dbt_portable     # coverage must stay at 80% or more
ruff check dbt_portable tests
mypy dbt_portable
bandit -q -r dbt_portable -c pyproject.toml
pip-audit --skip-editable
openspec validate --all --strict
```

CI runs the same on every PR, and looks for secrets in the history.

## Commits and PRs

Conventional Commits, checked in CI on every commit and on the PR title:
`<type>(<scope>): <description>`, 100 characters at most.

- Types: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`, `ci`. `merge` is only for the
  commit that merges a PR into `main`.
- Add `!` before the colon for a breaking change, and explain it in a `BREAKING CHANGE:` footer.
- The PR description names its change: `OpenSpec change: <name>`, or
  `OpenSpec change: none (reason)` for a trivial fix.

## Release

Push a tag on `main`:

```
git tag v0.3.0 && git push origin v0.3.0
```

The workflow runs the CI again, builds the package, and creates a GitHub Release with the
wheel, the sdist and the changelog. The version comes from the tag: there is nothing to edit.
`v0.3.0-rc.1` and `v0.3.0-beta.1` make a pre-release. Nothing goes to PyPI.
