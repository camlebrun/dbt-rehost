## Why

The tool is to be shown publicly. What a newcomer does first was never tested, and the repository holds what shouldn't be
public.

## What Changes

- CI installs the built wheel in an empty environment and converts an example, as a user would.
- The pair campaign runs on the Trino of `conformance/engines.sh` without running out of memory (900 MB today, 1800 MB
  was enough on 2026-12-27).
- The README starts with what the tool does, a short example and its limits.
- Personal notes and project values aren't in what gets published.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `cli-packaging`: a clean installation is tested.
- `docs`: the README says the limits before the promise.

## Impact

`.github/workflows/`, `conformance/trino/jvm.config`, `conformance/engines.sh`, `README.md`, `.gitignore`.
Workflow changes are explained and approved before being made. Making a repository public is a decision of its owner.
