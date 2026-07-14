## Why

Detection is currently regex matched against BigQuery's specific lexical quirks — it would find nothing on a Snowflake or Postgres source. It also conflates "can we auto-fix this" with "how sure are we this is correct" in a single `support` string, and is silent on incremental-materialization-strategy portability entirely.

## What Changes

- Detection stops being BigQuery-specific regex and becomes dialect-aware (sqlglot AST-based), so any sqlglot-supported source dialect can be scanned.
- Every SQL string handed to sqlglot has its Jinja (`{{ }}`/`{% %}`) blocks masked with placeholder identifiers first and restored after — sqlglot does not understand Jinja and will silently corrupt it otherwise.
- `Finding` gains an explicit `confidence` tier (`run-verified` / `compile-verified` / `sqlglot-unverified`), replacing the single ambiguous `support` string.
- `analyze` gains a new detection category: incremental materialization strategies (`incremental_strategy: merge|insert_overwrite|microbatch|...`) that are not guaranteed portable across the configured dialects.
- The existing idempotency guard (don't re-report an already-fixed occurrence) and Jinja-comment-block exclusion are ported to the new detection layer.

## Capabilities

### New Capabilities
- `pattern-detection`: dialect-aware, sqlglot-AST-based detection of non-portable SQL/YAML for an arbitrary source dialect, including Jinja-masking before any sqlglot pass and incremental-strategy portability warnings.

## Impact

- Replaces the regex-based `Rule.find()` machinery in `rules.py`/`rules_base.py` with sqlglot-AST-based detection.
- This is the largest single piece of work in the overall rearchitecture — depends on `dialect-config` and `type-function-probing` landing first.
