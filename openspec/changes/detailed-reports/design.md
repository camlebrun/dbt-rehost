## Decisions

**1. One model, two renderings.** Both files come from the same dictionary, so they can't
disagree. The JSON carries a `schema_version`, raised when a field is renamed or removed.

**2. `analyze` doesn't claim what it didn't check.** It compiles nothing, so a sqlglot
translation has the status `if_it_compiles`. `migrate` and `coexist` have compiled: there it is
`automatic` or `manual`.

**3. `--report` is opt-in.** `--dry-run` keeps its promise to write nothing unless asked.

**4. No absolute paths.** Reports are shared and committed: paths are relative to the project.
