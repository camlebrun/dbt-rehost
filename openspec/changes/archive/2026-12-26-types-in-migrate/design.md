## Context

`warehouse_types.read` compiles the project on the source, describes each query with `where false limit 0`, and saves a file. The
rules load this file. A model whose file or macros changed has no types: unknown, not stale.

## Goals / Non-Goals

**Goals:** the same rate as today with `types`, with one command. Never silent about missing types.

**Non-Goals:** using the types when the source is BigQuery. They would settle the cents of `round(a / b, 2)`, but each rule needs its own
proof: another change. Guessing a type.

## Decisions

### Read by default, and an option to stay offline
| Alternative | Why not |
|---|---|
| An option `--types`, off by default | the same trap as today: who doesn't know it loses 10 points |
| Only a warning | better than nothing, but still two commands |
| Ask on the screen | a CI can't answer |

### Only what is missing
Models with types that are still valid aren't asked again. With `--model`, only these models are read. Nothing to read: no connection.

### A failure never stops the command
No answer, a missing adapter, a model that isn't built on the source: the types of these models are unknown, and their rewrites are
left by hand as today. The command says how many models have no types, and why. Its exit code doesn't change.

A database that doesn't answer must not block: the reading stops after 120 seconds, `--types-timeout` changes it.

### A dry run writes nothing
The types are kept in memory. Only `types`, and `migrate` or `coexist` with `--yes`, write the file. `types` needed a temporary model
in `models/`, removed at the end. Every command now works on a copy of the project instead, `types` too: nothing is left behind,
even when it is stopped.

### After a migration
The SQL is the one of the target then. The types of the source can't be read again, and a second `migrate` is already said to be
wrong. The file is kept: it describes the project before.

### Where it stands in the arbitration
Nothing changes in the order, macro, sqlglot, then hand-written, nor in the confidence tiers. The types only choose between rewrites that
are already proven. They are read by dialect: **no table per pair**.

## Risks / Trade-offs

- [A connection where there was none] → BREAKING, said in the release notes, and `--no-types`.
- [Slower: dbt compiles the project once more] → only when types are missing, and the command says what it does first.
- [A cost on a warehouse] → no row is read. On Snowflake, a warehouse may wake up: the README says it.
- [Credentials in a shared CI] → nothing new is stored: the file has names and types, never data.
