## Context

`SOURCE_EXTERNAL_LOCATION_MAP` and `SEED_MISSING_COLUMN_TYPES` come from the v0 script of one project. They are matched
on a freshness threshold and on seed names. A project's own rules are already loaded through `rules:` in
`dbt_portable.yml`.

## Goals / Non-Goals

**Goals:** nothing of one project is applied to another.
**Non-Goals:** rewriting the other rules inherited from v0; cleaning the git history (see `prepare-public-release`).

## Decisions

- **Delete, don't disable.** No flag nor tag: the user's own rules file is the way in.
- **Show how to write it** as a custom rule, with invented names, so that the project that used it loses nothing.

## Risks / Trade-offs

- [The fuel project loses the behaviour] → give it its rules file before upgrading.
