## 1. pattern-detection rewrite

- [x] 1.1 Implement Jinja-block masking/unmasking helper (`{{ }}`/`{% %}` → placeholder identifiers → restore), reusable by any sqlglot-based rule
- [x] 1.2 Replace BigQuery-lexical-quirk regex rules with `sqlglot`-AST-based detection, parametrized on `--dialect-input`
- [x] 1.3 Introduce the `Finding.confidence` field (`run-verified` / `compile-verified` / `sqlglot-unverified`), replacing the current single `support` string's overloaded meaning
- [x] 1.4 Port the existing idempotency guard (already-fixed detection) to the new detection layer, generalized beyond the current 150-char lookbehind marker approach if needed
- [x] 1.5 Add incremental-materialization-strategy detection: scan `materialized`/`incremental_strategy` config and emit a distinct warning-level finding when the configured strategy isn't guaranteed portable across configured dialects
- [x] 1.6 Port the existing Jinja-comment-block exclusion (don't match inside `{# ... #}`) to the new detection layer
