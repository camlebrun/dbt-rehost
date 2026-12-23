## Why

The v0 `README.md` was a coverage-inventory for one project's specific findings (`dbt_fuel_project` on BigQuery/DuckDB), not documentation for a general package. Once the architecture changes (`dialect-config` through `rule-registry`) have landed, the docs need to describe the package as it actually is, not as the v0 script was.

## What Changes

- `README.md` is rewritten for the new package: installation, quickstart, command reference — dropping the v0 coverage-inventory format.
- A public-facing "arbitration procedure" doc (macro → sqlglot → hardcode) is written, derived from the `rewrite-strategies` change's design, for users who need to understand why a given finding wasn't auto-fixed.
- The deferred custom-macros-package decision (see `rule-registry`) is documented so a future contributor doesn't reintroduce copy-pasted macro generation.

## Capabilities

### Modified Capabilities
- None — this change is documentation-only, no testable behavior changes.

## Impact

- `README.md` rewrite; new docs for the arbitration procedure and the custom-macros deferral.
- Lands last — depends on the CLI command surface and arbitration procedure actually existing (`dialect-config` through `rule-registry`).
