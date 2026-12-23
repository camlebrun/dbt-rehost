## Why

`analyze` wrote one Markdown table, without the rule, the dialects concerned or the reason a
finding was left to a human. `migrate` and `coexist` left no record of what they did. Nothing
could be read by a script.

## What Changes

- One report, written both as Markdown and as JSON: summary, work left to a human with the
  reason, each rewrite before and after, files, and diffs.
- `analyze --out` writes both files. `migrate` and `coexist` write them with `--report`, also
  with `--dry-run`.
- Each finding gives its rule, dialects, column, status, rewrite or advice.

## Capabilities

### New Capabilities
- `reports`: content and formats of the report of a run.

## Impact

- New `audit.py`; `Finding` and `Match` have more fields, all optional.
- The Markdown layout of `analyze` changes. Its path doesn't.
