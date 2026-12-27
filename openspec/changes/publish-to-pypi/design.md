## Context

The publisher is registered on PyPI: project `dbt-rehost`, workflow `release.yml`, environment `pypi`.

## Decisions

- Trusted publishing with `uv publish`: no token, no new action.
- A job of its own, after the GitHub Release, so that only it gets `id-token: write`.
- A condition on the repository name: a tag elsewhere publishes nothing.

## Risks / Trade-offs

- A version on PyPI can't be replaced → the job runs only after CI and the release passed.
