## Why

The project is about to be made public and takes its definitive name, `dbt-rehost`, before anyone depends on the old one. The public copy also needs a history free of two names taken from a private project.

## What Changes

- **BREAKING** command `dbt-portable` → `dbt-rehost`; package and import `dbt_portable` → `dbt_rehost`.
- **BREAKING** project file `dbt_portable.yml` → `dbt_rehost.yml`, cache `.dbt_portable/` → `.dbt_rehost/`.
- **BREAKING** every name written into a converted project or a query (`dbt_portable_kept`, `dbt_portable_rows`, `DBT_PORTABLE_TYPES`) takes the new prefix.
- No alias and no fallback on the old names.
- The README says in its first sentence that the SQL is rewritten: "rehost" alone suggests a move without changes.
- History is copied to the private repository `camlebrun/dbt-rehost`, without `my-project` nor `my-bucket`, and without the old tags. The old repository is left as it is.
- First release there: `v1.0.0`. Making the repository public is not part of this change.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `cli-packaging`: distribution name and command
- `dialect-config`: command name in scenarios
- `docs`: README names the new tool and says first that the SQL is rewritten
- `reports`: command name
- `rewrite-strategies`: command name
- `rule-registry`: command name and project file

## Impact

Package directory, `pyproject.toml`, tests, `conformance/`, examples, docs, CI, project skills, `CLAUDE.md`. Archived changes keep the old name. A project configured for `dbt-portable` has to rename its file.
