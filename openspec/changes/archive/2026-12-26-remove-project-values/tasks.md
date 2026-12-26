## 1. Check

- [x] 1.1 Add a failing test: the sources and seeds of a project the tool never saw are left alone
- [x] 1.2 Read every rule of `rules.py` and `builtin_rules.py` for values of one project, and list them here: only `SOURCE_EXTERNAL_LOCATION_MAP` and `SEED_MISSING_COLUMN_TYPES`

## 2. Remove

- [x] 2.1 Delete the rules found, their tests and their exports
- [x] 2.2 Document the same thing as a project rule, with invented names

## 3. Prove

- [x] 3.1 The suite passes, the SQL written for `examples/fuel` is unchanged
- [x] 3.2 Checks of `verify`. The projects weren't built again: the SQL written for `examples/fuel` is identical
