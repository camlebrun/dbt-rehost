## Context

This change is deliberately last among the core-architecture changes (`dialect-config` → `type-function-probing` → `pattern-detection` → `rewrite-strategies` → `rule-registry`) because there needs to be a real, stabilized detection/strategy interface before exposing it publicly for extension.

## Goals / Non-Goals

**Goals:**
- Adding a new detection pattern or rewrite strategy should not require modifying this package's own source.
- Every registered rule must be honest about its confidence tier — same contract as built-in rules.

**Non-Goals:**
- Shipping a companion dbt package for custom macros. Deferred until a concrete gap (a function neither a dbt-core macro nor sqlglot can safely cover) is actually found.

## Decisions

**1. Custom macro distribution, if ever needed, is a separate dbt package — not generated files copied into a user's `macros/`.**
A copy-pasted macro is frozen text disconnected from this tool's probing/cache-invalidation mechanism and silently drifts. The dbt-native distribution channel (`packages.yml` + `dbt deps`, versioned via git tag) is the only acceptable mechanism if this is ever needed.

**2. Registration enforces the confidence-tier contract.** A registered rule that doesn't supply a way to determine its findings' confidence tier is rejected at registration time, not silently defaulted to an unverified guess — this keeps the "no ambiguous support string" guarantee from `pattern-detection` intact for external rules too.

## Risks / Trade-offs

- [Trade-off] Deferring the custom-macros companion package means some functions remain reported-but-not-auto-fixed for longer. Accepted — consistent with the existing "surface for a human rather than guess" philosophy; revisit only when a real gap is found.

## Migration Plan

Last of the core-architecture changes. Depends on `pattern-detection` and `rewrite-strategies` landing first.
