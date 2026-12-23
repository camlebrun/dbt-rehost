## 1. rewrite-strategies

- [x] 1.1 Implement the macro-resolution step: verify via compiled output which adapter-dispatched macro implementation (`<adapter>__<macro>` vs. `default__<macro>`) was actually used, not just that Jinja rendered
- [x] 1.2 Implement the sqlglot-transpile step, gated on Jinja masking and on compiling+diffing both source and target dialects before accepting the result
- [x] 1.3 Implement the manual-hardcode escape hatch, requiring an attached empirical verification record (`dbt show`/`dbt run` evidence) before a hardcoded expression can ship as auto-fixable
- [x] 1.4 Implement `migrate` command: one-way cutover, no source-dialect conditional preserved
- [x] 1.5 Implement `coexist` command: N-way dialect dispatch/ternary, verified idempotent on repeated runs
- [x] 1.6 Remove the old `fix --hybrid/--no-hybrid` flag pairing in favor of the explicit `migrate`/`coexist` commands
- [x] 1.7 Implement `verify` command: recompiles and diffs output across all configured dialects, non-zero exit on drift
- [x] 1.8 Implement `diff --out <file>` command: persists a Markdown source-vs-fixed diff
