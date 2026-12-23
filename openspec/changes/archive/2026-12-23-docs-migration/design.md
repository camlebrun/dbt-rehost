## Context

The v0 `README.md`'s coverage-inventory format (which BigQuery pattern maps to which DuckDB macro, tested how) described one project's empirical findings, not a general package's documentation. That content stays valuable as history — it remains in git — but is not the shape a `pip install dbt-portable` user needs.

## Goals / Non-Goals

**Goals:**
- Users can install, run a quickstart, and find a command reference without reading the whole codebase.
- Users who hit a "not auto-fixed" finding can understand why via the arbitration-procedure doc, without needing to read `design.md` of every prior change.

**Non-Goals:**
- Re-deriving the v0 coverage inventory for the new architecture. That was project-specific empirical data, not general package documentation.

## Decisions

**1. Documentation follows the architecture, not the other way around.** This change is sequenced last precisely so it describes what was actually built (`dialect-config` through `rule-registry`), not an aspirational command surface.

## Migration Plan

Last change in the sequence. Depends on `dialect-config`, `type-function-probing`, `pattern-detection`, `rewrite-strategies`, and `rule-registry` all being implemented.
