## Why

The project is made public as `dbt-rehost`: it has to install with `pip install dbt-rehost`.

## What Changes

- A release tag also publishes to PyPI, only from `camlebrun/dbt-rehost`, by trusted publishing.
- The source package holds only the package, the README, the licence and `pyproject.toml`.
- The README installs from PyPI and links to GitHub with full addresses.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `cli-packaging`: what is published, and from where

## Impact

`release.yml`, `pyproject.toml`, `README.md`, `CONTRIBUTING.md`, `CLAUDE.md`.
