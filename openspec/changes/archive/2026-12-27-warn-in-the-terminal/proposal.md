## Why

The rule of the tool is: the SQL it writes is right, and what it can't make right is warned. Today `migrate` ends with
"31 file(s) would change" and a green check, and says nothing of the 36 lines left by hand. They are only in the report,
which is written when `--report` is given.

## What Changes

- `migrate`, `coexist` and `diff` end with what is left: lines to do by hand, lines to check, each counted, with the
  first ones shown as `file:line` and why.
- Without `--report`, the message says how to get all of them.
- No change of exit code. Nothing **BREAKING**.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `reports`: what is left is said on screen.

## Impact

`cli.py`, `audit.py`, their tests, README.
