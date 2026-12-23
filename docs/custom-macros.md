# Why dbt-portable ships no macros

**Decision**: no command writes `.sql` macro files into a project's `macros/`, and none should
be added.

A copied macro is frozen text. dbt-portable checks what each adapter renders and does it again
when the adapter's version changes; it can't do that for a file that now belongs to someone
else's project. The copy would drift, without any error.

**What to do instead**

- A pattern specific to one project: a rule or a strategy in a
  [rule file](../README.md#add-your-own-rules). It can call a macro the project already has.
- A gap that neither a dbt macro nor sqlglot covers, in several projects: a separate dbt
  package, versioned with git tags and installed with `packages.yml` and `dbt deps`.

That package doesn't exist: no such gap has been found so far. Until then, these cases are
reported and left to a human (see [arbitration.md](arbitration.md)).
