## 1. rewrite-strategies

- [ ] 1.1 Implement the macro-resolution step: verify via compiled output which adapter-dispatched macro implementation (`<adapter>__<macro>` vs. `default__<macro>`) was actually used, not just that Jinja rendered
- [ ] 1.2 Implement the sqlglot-transpile step, gated on Jinja masking and on compiling+diffing both source and target dialects before accepting the result
- [ ] 1.3 Implement the manual-hardcode escape hatch, requiring an attached empirical verification record (`dbt show`/`dbt run` evidence) before a hardcoded expression can ship as auto-fixable
- [ ] 1.4 Implement `migrate` command: one-way cutover, no source-dialect conditional preserved
- [ ] 1.5 Implement `coexist` command: N-way dialect dispatch/ternary, verified idempotent on repeated runs
- [ ] 1.6 Remove the old `fix --hybrid/--no-hybrid` flag pairing in favor of the explicit `migrate`/`coexist` commands
- [ ] 1.7 Implement `verify` command: recompiles and diffs output across all configured dialects, non-zero exit on drift
- [ ] 1.8 Implement `diff --out <file>` command: persists a Markdown source-vs-fixed diff
