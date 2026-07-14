# cross_database_portability

Audits and fixes BigQuery-only SQL/YAML in `models/`/`macros/` that isn't
portable to another dbt adapter (default: `duckdb`), by rewriting it to dbt
cross-database macros — or, where no macro exists, a `target.type` ternary
whose non-BigQuery branch was verified (empirically, not assumed) to be
correct SQL.

```
uv run python3 -m scripts.cross_database_portability analyze [paths...]
uv run python3 -m scripts.cross_database_portability fix [paths...] --yes
uv run python3 -m scripts.cross_database_portability probe-types
uv run python3 -m scripts.cross_database_portability probe-functions
```

All BigQuery↔target type/function literals are resolved by compiling
(`dbt compile --target <dialect>`) and caching the result
(`scripts/type_map.json`, `scripts/function_map.json`) — never hand-typed.
See `openspec/changes/archive/2026-07-13-duckdb-contract-type-portability/adr-type-mapping-strategy.md`.

This file is the coverage inventory: every pattern the tool knows about,
whether it's auto-fixed, and how it was tested. Regenerate/update this table
whenever a rule is added or a manual finding is promoted to auto-fixable —
`rules.py`/`constants.py` are the source of truth if this drifts.

## Cast types (7 abstract types → `CAST_TYPE_CANDIDATES`)

All auto-fixed. Every mapping is resolved by `TypeProber` compiling a probe
model against each dialect (`type_probe.py`), not hand-typed — see the long
comment on `CAST_TYPE_CANDIDATES` in `constants.py` for why `float64` in
particular went through two reversed decisions (`type_float()` measured to
silently lose precision on DuckDB; `type_numeric()` hardcodes a scale
BigQuery doesn't; settled on the `DECIMAL`/`NUMERIC` synonym, sqlglot-verified
identical on both dialects).

| Abstract type | Macro/literal used | Tested |
|---|---|---|
| `string` | `dbt.type_string()` | Probed (`type_map.json`) |
| `int64` | `dbt.type_bigint()` | Probed |
| `float64` | `api.Column.translate_type('numeric')` | `dbt show --inline` precision measurement (`docs/cross_database_portability_learnings.md`) — `type_float()`/`type_numeric()` both measured unsafe, `translate_type('numeric')` settled on as broadly portable (final decision, §7.7 of the archived `openspec/changes/archive/2026-07-13-duckdb-contract-type-portability/tasks.md`) |
| `date` | `api.Column.translate_type('date')` | Probed |
| `timestamp` | `dbt.type_timestamp()` | Probed |
| `numeric` | `dbt.type_numeric()` | Probed |
| `bool` | `dbt.type_boolean()` | Probed |
| `numeric(p,s)` / `decimal(p,s)` | keyword rewrite → `DECIMAL(p, s)` | sqlglot transpile-verified (bigquery→duckdb, bigquery→trino) |
| `bignumeric(p,s)` | — | **Not auto-fixed.** sqlglot's bigquery→duckdb transpile confirmed broken (`DECIMAL(38, 5)(20, 4)`); DuckDB's `DECIMAL` precision cap (38) is below BigQuery's `BIGNUMERIC` range (~76). `SUPPORT_MANUAL`. |

Also: contract `data_type:`/seed `column_types:` YAML literals use the same
probed values via a `target.type` ternary (`SUPPORT_TARGET_TERNARY`) — the
`dbt.*` macro namespace is unavailable when dbt renders `properties.yml`
(verified: `'dbt' is undefined`), so YAML can't use the macro form SQL does.

## SQL patterns with a dedicated Rule (auto-fixed)

| Pattern | Rule | How it's fixed | Tested |
|---|---|---|---|
| `` `identifier` `` (backtick-quoted) | `BACKTICK_IDENTIFIER_RULE` | `{{ adapter.quote('identifier') }}` | Compile-checked |
| `cast(x as T)` / `safe_cast(x as T)` | `build_cast_rule()` | `{{ dbt.safe_cast(...) }}` (both collapse to the same null-on-failure macro) | Compile-checked; word-boundary bug found+fixed (§7.6 of `openspec/changes/archive/2026-07-13-duckdb-contract-type-portability/tasks.md`) |
| `"double quoted string with an apostrophe"` | `DOUBLE_QUOTED_LITERAL_RULE` | `{{ dbt.escape_single_quotes("...") }}` | `dbt build`, real French region/department names (Côte-d'Or etc.) |
| `date_diff(...)` / `datetime_diff(...)` / `timestamp_diff(...)` | `DATEDIFF_RULE` | `{{ dbt.datediff(...) }}` (args reordered: BigQuery `DIFF(a,b)=a-b`, dbt macro is `(first,second)`) | Compile-checked both targets |
| `date_add(...)` / `date_sub(...)` | `DATEADD_RULE` | `{{ dbt.dateadd(...) }}` (`date_sub`'s interval negated) | Compile-checked both targets |
| bare `current_date()` | `BARE_CURRENT_DATE_RULE` | `{{ dbt.cast(dbt.current_timestamp(), api.Column.translate_type('date')) }}` | Compile-checked both targets |
| `CONCAT(a, b, ...)` | `CONCAT_RULE` | `{{ dbt.concat([...]) }}` | Compile-checked both targets |
| `REGEXP_CONTAINS(value, pattern)` | `REGEXP_CONTAINS_RULE` | BigQuery kept verbatim; DuckDB branch via `sqlglot.transpile(read='bigquery', write='duckdb')` | sqlglot-transpile-verified generic (also checked against non-hardcoded functions: `FORMAT_DATE`, `GENERATE_UUID`, `SPLIT`/`ARRAY_TO_STRING`) |
| `APPROX_QUANTILES(x, n)[OFFSET(k)]` | `APPROX_QUANTILES_OFFSET_RULE` | BigQuery kept verbatim; DuckDB branch = `approx_quantile(x, k/n)` — **not** sqlglot (see below) | Unit-tested (`find`/`fix`/idempotence), `dbt compile` both targets confirmed correct rendering. **Not yet run-tested** (`dbt build`/`dbt show` to compare actual median values BigQuery vs. DuckDB) — open item |
| stray `dbt.type_float()` already in source | `STRAY_TYPE_FLOAT_RULE` | Rewritten to the current `float64` candidate | Compile-checked |

### Why `APPROX_QUANTILES(...)[OFFSET(...)]` doesn't use sqlglot

Checked first, since sqlglot is the tool's established fallback for
unmappable BigQuery-only expressions (`REGEXP_CONTAINS`). sqlglot's *parser*
models this correctly (`ApproxQuantiles` wrapped in a `Bracket`/`offset`
node — verified via `sqlglot.parse_one(..., read='bigquery')`), but its
DuckDB *generator* has no transform for that node shape and falls back to a
generic render: `APPROX_QUANTILES(x, 100)[OFFSET(50)]` →
`APPROX_QUANTILE(x, [0, 0.01, ..., 1])[51]` — numerically wrong (DuckDB's
`approx_quantile(x, pos)` takes a single fraction per its own docs, not an
array; even if it didn't error, index `51` into a 101-element array is the
99th percentile, not the 50th). A generation-coverage gap for this dialect
pair, not a parsing bug. Since BigQuery's `APPROX_QUANTILES(expr, n)` always
returns an `(n+1)`-element array where slot `i` is the `i/n` quantile,
`OFFSET(k)` mechanically means fraction `= k/n` — computed from the two
numbers in each match, not hardcoded.

## Functions with a native macro but no safe auto-fix (`SUPPORT_MANUAL`)

Argument order/shape varies enough across adapters that a regex rewrite
would be unsafe. `analyze` reports these; `fix` does not touch them — a human
applies the macro from `MACRO_REFERENCE`.

| BigQuery function | dbt macro | Note |
|---|---|---|
| `MD5(...)` | `dbt.hash(field)` | |
| `LENGTH(...)` | `dbt.length(expression)` | |
| `STRPOS(...)` | `dbt.position(substring_text, string_text)` | dbt arg order reversed vs. BigQuery |
| `REPLACE(...)` | `dbt.replace(field, old_chars, new_chars)` | |
| `RIGHT(...)` | `dbt.right(string_text, length_expression)` | |
| `SPLIT(...)` | `dbt.split_part(string_text, delimiter_text, part_number)` | |
| `STRING_AGG(...)` | `dbt.listagg(measure, delimiter_text, order_by_clause, limit_num)` | |
| `LOGICAL_OR(...)` | `dbt.bool_or(expression)` | |
| `ANY_VALUE(...)` | `dbt.any_value(expression)` | |
| `CURRENT_TIMESTAMP(...)` | `dbt.current_timestamp()` | |
| `ARRAY_CONCAT(...)` | `dbt.array_concat(array_1, array_2)` | |
| `DATE_TRUNC(...)` | `dbt.date_trunc(datepart, date)` | dbt arg order reversed vs. BigQuery |
| `LAST_DAY(...)` | `dbt.last_day(date, datepart)` | |

## Probed but not yet wired into `analyze`/`fix` (open follow-up)

`FunctionProber` (`function_probe.py`) already probes and caches *all 34*
documented cross-database macros — including every function in the table
above — via `probe-functions`, cross-checked against sqlglot where a native
BigQuery equivalent exists (`function_map.json`). But wiring those cached
results into an actual `Rule` that `analyze`/`fix` use (so the manual list
above could shrink, or at least link a verified candidate literal per
finding) is genuinely unwired — no `Rule` in `rules.py` consumes
`function_map.json` yet. Not tracked as an open task in any active change
(descoped, not resolved); pick it up as a fresh change if the manual list
above becomes a real friction point.

Probed-and-cached, no dedicated Rule at all (would currently show up as an
unflagged bare function call if used, same blind spot `APPROX_QUANTILES` had
before this session): `except()`, `intersect()`, `array_append()`,
`array_concat()` (has a manual-finding entry above, but only for the raw
`ARRAY_CONCAT` spelling — not cross-referenced with the probed cache),
`array_construct()`, `listagg()`, `escape_single_quotes()` (has a dedicated
Rule for the *literal* case — `DOUBLE_QUOTED_LITERAL_RULE` — but not for an
existing bare `escape_single_quotes`-shaped call), `string_literal()`,
`any_value()`, `bool_or()`, `cast_bool_to_text()`, `equals()`, `date()`,
`date_trunc()`, `last_day()`.

## Aggregate expressions feeding a decimal-contracted column (auto-fixed)

Not a `Rule` in `rules.py` — handled by a separate cross-file module,
`contract_consistency.py`, since it needs both a model's `.sql` (the
aggregate expression) and its `.yml` (the contract's declared type) to
decide anything. An `avg()`/`min()`/`max()`/`approx_quantiles()` call
(optionally wrapped in `round(..., n)`) feeding a `decimal`/`numeric`
contracted output column is wrapped in
`{{ dbt.safe_cast(expr, api.Column.translate_type('numeric')) }}`,
unconditionally (no `target.type` ternary) — the same `translate_type`
mechanism used for `float64` casts above, since it resolves each adapter's
own native NUMERIC/DECIMAL default. **Not** `CAST(expr AS DECIMAL(p, s))`:
that parameterized-type form was tried first and broke a real
`dbt run --target duckdb` on a microbatch model with
`Parameterized types are not allowed in CAST expressions` — DuckDB's binder
rejects a parameterized CAST type coexisting with the bind parameters
microbatch uses to filter each batch's time window. An expression whose
value genuinely differs per dialect (e.g. `median_fuel_price`'s
`approx_quantiles(...)[offset(...)]` on BigQuery vs. `median(...)` on
DuckDB) keeps its `target.type` ternary, but hoisted to wrap two whole
`safe_cast(...)` calls — one per branch — rather than embedded as the
`safe_cast` string argument, since Jinja doesn't re-evaluate `{% if %}`
inside an already-open string literal.

## Source-level `database:` (auto-fixed)

Found by running `dbt run --target duckdb` end to end (not just `dbt compile`)
— out of scope for cast/function/contract patterns, a new category.
`models/sources/*.yml` hardcoding `database: <bigquery_project_id>` makes
`source(...)` resolve to a catalog that only exists on BigQuery
(`Binder Error: Catalog "my-project" does not exist!` on DuckDB).
`SOURCE_DATABASE_RULE` rewrites it to
`database: "{{ '<literal>' if target.type == 'bigquery' else target.database }}"`
— no probing needed, `target.database` is standard dbt context on every
adapter. `build_source_external_location_rules` (the DuckDB-only
`read_parquet(...)` escape hatch for these same sources) nests its
`external_location:` insertion under `meta:`, not directly under `config:`,
to avoid dbt-core's `CustomKeyInConfigDeprecation` — verified against
dbt-duckdb's own source that it reads the value from the same merged dict
either way, so this is a pure deprecation fix, no behavior change.

## Convergence and scoping bugs found and fixed

`fix --yes` is meant to converge in a single pass and be idempotent — these
bugs broke that guarantee and are worth knowing about if `fix`/`analyze`
ever seem to need more than one run again:

- **An explicit `paths` argument used to override every `FileGroup`'s own
  `roots`.** `fix --yes models/ macros/ seeds/` (all three at once) made the
  seed-only `FileGroup` (`roots: ["seeds"]`) also scan `.yml` files under
  `models/`. Its `build_seed_column_type_rule` regex (`<word>: string`/
  `<word>: numeric`, not otherwise scoped) matched `data_type: string` in
  model contract YAML, computed an independent (wrong) fix, and silently
  clobbered the correct contract fix for the same file in the same pass —
  since both fixes are computed independently from the same on-disk
  original and only the last one written wins. Fixed in `scanner.py`:
  `paths` is now intersected with each group's `roots`, never used in place
  of them.
- **Rules could match inside Jinja comment blocks.** `{# ... #}`/
  `{#- ... -#}` content is documentation, not live SQL, but nothing stopped
  a rule's regex from matching backtick-quoted prose or keyword-looking text
  inside one — confirmed this had already corrupted a docstring in
  `macros/export_to_parquet.sql` (`adapter.quote(...)` calls injected into
  prose). Fixed once at the shared `RegexRule`/`ConcatRule` base in
  `rules_base.py`, not per rule.
- **A ternary rule's idempotency check used too narrow a lookbehind window.**
  `APPROX_QUANTILES_OFFSET_RULE` and the other `target.type == 'bigquery'`
  ternary rules checked only the last 60 characters for their marker. Once
  the aggregate-precision fix above started wrapping their output in
  further Jinja, the marker landed just past that window — `analyze`
  re-flagged an already-fixed occurrence as new, and a second `fix` would
  have nested a duplicate ternary. Widened to 150 characters, generously
  past every wrapper this repo currently produces.
- **`OUTPUT_COLUMN_PATTERN` (`contract_consistency.py`) could misparse an
  already-fixed column's own inner `AS`** (inside `CAST(... AS
  DECIMAL(p,s))`) as the terminating column alias, silently skipping
  re-detection. Fixed with a negative lookahead excluding SQL type keywords
  as the alias.

## Known gaps — confirmed not portable, no fix path yet

- `QUALIFY` — checked in this session (used in `int_fuel_price_enriched.sql`):
  **not actually a gap**, DuckDB 1.5.4 supports `QUALIFY` natively (verified:
  `duckdb.connect().sql("SELECT 1 QUALIFY row_number() over () = 1")`
  succeeds). No rule needed.
- Any BigQuery-only function/expression not in `MACRO_REFERENCE`,
  `BIGQUERY_MACRO_AVAILABLE_NO_AUTOFIX`, or one of the dedicated-Rule
  patterns above is **silently invisible to `analyze`** — it was found this
  way twice now (`APPROX_QUANTILES`/`OFFSET`, `SAFE_CAST` collision fixed in
  §7.6). Treat a clean `analyze` report as "no *known* pattern found", not
  "portable" — a `dbt compile --target <other-dialect>` on the actual model
  is still the only real confirmation.
