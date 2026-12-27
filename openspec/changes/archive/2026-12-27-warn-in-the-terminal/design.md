## Context

The counts already exist in the report that `audit.build` makes.

## Goals / Non-Goals

**Goals:** nobody reads a success where something is left to do.
**Non-Goals:** a new report format; failing the command.

## Decisions

- **Same source as the report**, so both give the same numbers.
- **Show a few lines, not all**: a long list is scrolled past.

## Risks / Trade-offs

- [A CI that reads the output] → the exit code doesn't change.
