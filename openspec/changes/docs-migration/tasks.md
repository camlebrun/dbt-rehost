## 1. Documentation migration

- [ ] 1.1 Rewrite `README.md` for the new package (installation, quickstart, command reference) — drop the v0 coverage-inventory format, which described one project's specific findings, not a general package
- [ ] 1.2 Write a public-facing "arbitration procedure" doc (macro → sqlglot → hardcode) derived from `design.md`, for package users who need to understand why a given finding wasn't auto-fixed
- [ ] 1.3 Document the deferred custom-macros-package decision so a future contributor doesn't reintroduce copy-pasted macro generation
