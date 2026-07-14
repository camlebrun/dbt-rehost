## Why

Once detection (`pattern-detection`) and rewrite strategy (`rewrite-strategies`) have a stable interface, external consumers need a way to add their own detection rules or rewrite strategies without forking the package — otherwise every project-specific pattern becomes a fork.

## What Changes

- A public Python API lets a consuming project register a custom detection rule or rewrite strategy.
- Registered rules must supply a confidence-tier resolution strategy from the same enumeration as built-in rules; the registry rejects a rule that doesn't.
- `rules list` shows every registered rule (built-in and external), including support level and confidence-tier behavior.
- Custom dbt macros shipped by this project (for gaps neither a dbt-core macro nor sqlglot can safely cover) are explicitly out of scope for this package: **if** a real gap is found, it ships as a separate, versioned dbt package (git-installable via `packages.yml`), never as generated files copy-pasted into a user's `macros/` directory.

## Capabilities

### New Capabilities
- `rule-registry`: public API to register custom detection/rewrite rules without forking the package.

## Impact

- Depends on `pattern-detection` and `rewrite-strategies` having stabilized enough to expose a real extension interface.
- No custom-macros package is created by this change — deferred until a concrete gap justifies it.
