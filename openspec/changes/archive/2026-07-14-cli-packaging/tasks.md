## 1. Packaging walking skeleton

- [x] 1.1 Restructure repo root files into a `dbt_portable/` package directory (move, don't rewrite logic yet)
- [x] 1.2 Write a minimal `pyproject.toml` (build backend `hatchling`, package metadata, `dbt-portable` console-script entry point pointing at `dbt_portable.cli:main`)
- [x] 1.3 Declare `sqlglot`, `pyyaml`, `rich` as runtime dependencies; declare `dbt-core` under an optional `[dbt]` extra
- [x] 1.4 Verify `pip install -e .` succeeds in a clean virtualenv and `dbt-portable --version` runs
- [x] 1.5 Add `LICENSE` and a minimal `README.md` describing the package's purpose (not the full coverage inventory yet — that migrates later)
