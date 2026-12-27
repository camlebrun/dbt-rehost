# 2. Read dbt's metadata first

Date: 2026-12-27. Status: accepted.

## Context

A rewrite may only use what the source says ([ADR 1](0001-write-only-what-the-source-says.md)). Some of it is lost on the
way: on Postgres, the types of a query come from `pg_typeof`, which says `numeric` for `numeric(12,2)`.

Measured on 2026-12-27 on PostgreSQL 17, on a column declared `numeric(12,2)`:

| Source | Says |
|---|---|
| `adapter.get_columns_in_relation`, called in `dbt compile` | `numeric(12,2)`, and `numeric(10,0)`, `bigint` |
| `adapter.get_column_schema_from_query` | `DECIMAL` |
| the manifest, `data_type` of a source column | `numeric(12,2)`, as written in the yml |
| the manifest, `column_types` of a seed | `numeric(9,2)`, as written in the yml |

## Decision

To learn something about a project, use what dbt already knows, in this order, before reading it any other way.

1. **The columns of the relations a model reads**, from the adapter. Metadata only: no row is read.
2. **What the project declares and dbt applies**, from the manifest: a seed's `column_types`, and `data_type` under an
   enforced contract. A `data_type` that nothing enforces is documentation and can be wrong: it isn't used.
3. **The types of the query's result**, as today.

- The tool opens no connection of its own: what an adapter doesn't give through dbt is unknown.
- A column is linked to its relation only when there is no doubt. Two relations with its name, or a name defined again in
  the model, mean unknown.
- Unknown stays unknown (ADR 1).

## Consequences

- One way to connect, and one set of credentials: the project's profile.
- What is read depends on what was built in the source, as today.
- An adapter that hides a precision keeps the line by hand.
- Each adapter has to be checked by execution before its metadata is relied on.
