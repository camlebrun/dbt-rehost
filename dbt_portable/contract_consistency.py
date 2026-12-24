"""Cross-file checks: a model's `.yml` contract vs. what its `.sql` actually
computes. `rules.py`'s `Rule` classes only see one file at a time, so these
live separately rather than being forced into that single-file interface.

Two generic checks, neither tied to a specific file/column/macro name:

1. Bare decimal/numeric passthrough — a contract column typed bare
   `decimal`/`numeric` (no precision/scale) whose SQL value is a raw,
   uncast passthrough. First found on `fuel_price` (`price AS fuel_price`,
   no cast at all), but detected here as the general shape: any
   decimal/numeric-contracted column with zero cast/macro call anywhere in
   its value expression.

2. Precision drift — a contract column typed bare `decimal` whose value
   expression calls a macro that itself casts to an *explicit*
   precision/scale (`CAST(... AS DECIMAL(p, s))`, e.g. what
   `DECIMAL_DIVISION_RULE` in rules.py produces). First found on
   `latitude`/`longitude` via `format_coordinate()`, but detected here by
   resolving whichever macro the column's SQL actually calls, not by
   naming that macro.

3. Uncast aggregate (`avg`/`min`/`max`/`approx_quantiles`) feeding a
   decimal-contracted output — a contract column typed `decimal`/`numeric`
   whose value expression calls one of these (optionally wrapped in
   `round(..., n)`) without being wrapped in `dbt.safe_cast(...,
   api.Column.translate_type('numeric'))`. Not just a DuckDB problem: a real
   `dbt build --target dev` (BigQuery) run confirmed `ROUND(AVG(FLOAT64), 3)`
   does NOT auto-promote to the contract's declared `NUMERIC` there either —
   an earlier version of this fix scoped the cast to
   `target.type == 'duckdb'` only, on the untested assumption that BigQuery
   was fine; it wasn't. `dbt.safe_cast(expr, api.Column.translate_type
   ('numeric'))` (the mechanism this tool already uses for `float64` casts,
   see CAST_TYPE_CANDIDATES in constants.py, and the pattern documented at
   https://docs.getdbt.com/reference/dbt-jinja-functions/cross-database-macros#safe_cast)
   is used unconditionally instead of a per-dialect ternary — it renders
   each adapter's own native NUMERIC/DECIMAL default, so it's correct on
   every dialect this tool targets (bigquery, duckdb, and by the same
   reasoning any other dbt adapter with a NUMERIC-family type), not just the
   one pair that happened to get tested by hand. First found on
   `avg_fuel_price` in `agg_daily_fuel.sql`; `min_fuel_price`/
   `max_fuel_price`/`median_fuel_price` in the same file have the identical
   shape (an aggregate feeding a decimal contract column with no cast at
   all) and are covered by the same general rule, not a per-column special
   case.

4. Default precision on every remaining bare decimal/numeric contract
   column — independent of whether the underlying SQL is now correctly
   typed (checks 1-3 above), DuckDB emits a `Detected columns with numeric
   type and unspecified precision/scale` WARNING for *any* enforced-contract
   column whose `data_type:` is the bare keyword `decimal`/`numeric` with no
   precision/scale at all. Every column not already given a more specific
   precision by check 2 (precision drift) is qualified to `decimal(18,3)`/
   `numeric(18,3)` — DuckDB's own default for the bare keyword — so the
   warning never fires, regardless of which file/column it's on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from dbt_portable.constants import SUPPORT_NATIVE
from dbt_portable.findings import Finding

# `- name: <col>` through to (not including) the next `- name:` at the same
# indent, or end of file — one contract column's full YAML block.
CONTRACT_COLUMN_BLOCK_PATTERN = re.compile(
    r"^[ \t]*-\s*name:\s*(?P<col>\w+)\s*\n(?P<body>(?:(?!^[ \t]*-\s*name:).)*)",
    re.MULTILINE | re.DOTALL,
)
# Every fix in this module deliberately touches only the `target.type ==
# 'duckdb'` branch of a contract's `data_type:` ternary, leaving the
# `bigquery` (`else`) branch byte-for-byte untouched (see DECIMAL_DIVISION_RULE
# in rules.py for why — BigQuery's own precision-loss behavior here was never
# verified against a live contract check). Anchoring specifically to the
# duckdb branch (not "first bare occurrence in the block") matters: an
# earlier position-based version ("first bare `'decimal'`/`'numeric'` token")
# worked by coincidence only because the duckdb branch is written first in
# this repo's ternary convention — once that branch got qualified, "first
# bare occurrence" shifted to the (deliberately untouched) bigquery branch on
# a later pass and wrongly qualified it too (confirmed empirically). This
# pattern instead requires the literal be immediately followed by
# ` if target.type == 'duckdb'`, so it can only ever match the duckdb branch,
# regardless of which branch (if any) is already qualified.
DUCKDB_BRANCH_DECIMAL_TOKEN_PATTERN = re.compile(
    r"'(?P<type>decimal|numeric)'(?=\s+if\s+target\.type\s*==\s*'duckdb')", re.IGNORECASE
)

# One SELECT-list output entry: `, <expr>` then (optionally on the next line)
# `AS <alias>`. `expr` is captured non-greedily up to the `AS` so it can be a
# bare identifier OR a `{{ macro(...) }}` call OR a bigger expression.
#
# The negative lookahead excludes an `AS <TYPE_KEYWORD>` inside expr itself
# from terminating the match — e.g. an already-fixed `CAST(round(avg(x), 3)
# AS DECIMAL(18, 3))` contains its own `AS`, which (without this guard) the
# non-greedy `.+?` stops at first, misparsing `alias` as the literal word
# `DECIMAL` instead of the real column alias after `))`. Since no column in
# this repo is ever named after a bare SQL type keyword, excluding those
# names from matching as `alias` is safe and lets `.+?` keep extending past
# the inner `AS` to the real one (confirmed: fixed `avg_fuel_price`, silently
# skipped by re-detection before this fix — see `_fix_avg_precision`).
SQL_TYPE_KEYWORD_PATTERN = (
    r"(?:DECIMAL|NUMERIC|BIGNUMERIC|INT64|BIGINT|INT|VARCHAR|STRING|TEXT|BOOLEAN|BOOL|"
    r"DATE|TIMESTAMP|FLOAT64|FLOAT|DOUBLE)\b"
)
OUTPUT_COLUMN_PATTERN = re.compile(
    r",\s*(?P<expr>.+?)\s*\n?\s*AS\s+(?!" + SQL_TYPE_KEYWORD_PATTERN + r")(?P<alias>\w+)\b",
    re.IGNORECASE | re.DOTALL,
)
BARE_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][\w.]*$")
MACRO_CALL_PATTERN = re.compile(r"\{\{\s*(?P<macro>\w+)\(")
EXPLICIT_DECIMAL_CAST_PATTERN = re.compile(r"AS\s+DECIMAL\(\s*(?P<p>\d+)\s*,\s*(?P<s>\d+)\s*\)\s*\)", re.IGNORECASE)
# avg/min/max/approx_quantiles: every aggregate this repo feeds into a
# decimal-contracted output column. `(?<!dbt\.)` excludes an already-fixed
# `dbt.safe_cast(...)` call's own internals from re-matching (mirrors the
# same guard used throughout rules.py, e.g. MANUAL_FUNCTION_RULE).
AGG_CALL_PATTERN = re.compile(r"(?<!dbt\.)\b(?:avg|min|max|approx_quantiles)\s*\(", re.IGNORECASE)
# The canonical fixed form: `{{ dbt.safe_cast(..., api.Column.translate_type
# ('numeric')) }}`, either standalone (avg/min/max) or, for an expr with an
# embedded `target.type` ternary (median), one such call per branch (see
# `_safe_cast_numeric_expr` — NOT `CAST(... AS DECIMAL(p,s))`, which breaks
# DuckDB's microbatch materialization; see that function's docstring).
DECIMAL_CAST_WRAPPED_PATTERN = re.compile(
    r"^\{\{\s*dbt\.safe_cast\(.*api\.Column\.translate_type\(\s*['\"]numeric['\"]\s*\)\s*\)\s*\}\}$",
    re.IGNORECASE | re.DOTALL,
)
# The stale, superseded fixed form (target.type == 'bigquery' branch kept the
# raw aggregate verbatim, target.type == 'duckdb' branch cast to a hardcoded
# DECIMAL(p,s)) — matched so `fix` can upgrade an already-once-fixed file to
# the new safe_cast/translate_type form, not just detect never-fixed files.
STALE_TERNARY_DECIMAL_CAST_PATTERN = re.compile(
    r"^\{%-?\s*if\s+target\.type\s*==\s*'bigquery'\s*-?%\}(?P<bq>.+?)\{%-?\s*else\s*-?%\}"
    r"CAST\(.+?\s+AS\s+DECIMAL\(\d+\s*,\s*\d+\)\)\{%-?\s*endif\s*-?%\}$",
    re.IGNORECASE | re.DOTALL,
)
DEFAULT_DECIMAL_PRECISION = ("18", "3")  # matches DuckDB's own bare-`decimal` default

# A *table-qualified* column reference passed straight through with no
# `AS <alias>` at all — the implicit output name is its own last dot-segment
# (e.g. `, stg_x.fuel_price` outputs a `fuel_price` column). Requires a
# qualifier (unlike BARE_IDENTIFIER_PATTERN's OUTPUT_COLUMN_PATTERN case,
# which requires an explicit `AS`): an *unqualified* bare reference with no
# `AS` is usually a later CTE re-reading a column it (or an earlier CTE)
# already computed and cast correctly — flagging every one of those produced
# dozens of false positives (e.g. `agg_daily_fuel`'s final `SELECT
# avg_fuel_price FROM by_station`, already-decimal, not a raw source column).
# `check_model_pair` additionally excludes any qualifier matching a CTE
# defined in the same file, so only genuine upstream `ref()`/`source()`
# table aliases are flagged. Excludes matches immediately followed by `AS`
# (that's OUTPUT_COLUMN_PATTERN's job) via the negative lookahead.
NO_ALIAS_PASSTHROUGH_PATTERN = re.compile(
    r",\s*(?P<qualifier>\w+)\.(?P<alias>\w+)\s*\n(?!\s*AS\b)",
    re.IGNORECASE,
)
CTE_NAME_PATTERN = re.compile(r"^[ \t]*,?\s*(?P<cte>\w+)\s+AS\s*\(", re.MULTILINE | re.IGNORECASE)


@dataclass(frozen=True)
class BarePassthroughIssue:
    sql_path: Path
    line: int
    alias: str
    expr: str

    def finding(self) -> Finding:
        return Finding(
            file=self.sql_path,
            line=self.line,
            kind=f"bare passthrough for decimal contract column '{self.alias}'",
            snippet=f", {self.expr} ... AS {self.alias}",
            macro=f"dbt.safe_cast('{self.expr}', 'decimal')",
            support=SUPPORT_NATIVE,
            rule="contract-consistency",
            dialects=("duckdb",),
        )


@dataclass(frozen=True)
class PrecisionDriftIssue:
    yml_path: Path
    sql_line: int
    alias: str
    macro_name: str
    precision: str
    scale: str

    def finding(self) -> Finding:
        return Finding(
            file=self.yml_path,
            line=self.sql_line,
            kind=f"contract '{self.alias}' bare decimal, but {self.macro_name}() casts to DECIMAL({self.precision},{self.scale})",
            snippet="data_type: ... 'decimal' ...",
            macro=f'data_type: "decimal({self.precision},{self.scale})"',
            support=SUPPORT_NATIVE,
            rule="contract-consistency",
            dialects=("duckdb",),
        )


@dataclass(frozen=True)
class DefaultPrecisionIssue:
    yml_path: Path
    alias: str

    def finding(self) -> Finding:
        p, s = DEFAULT_DECIMAL_PRECISION
        return Finding(
            file=self.yml_path,
            line=0,
            kind=f"contract '{self.alias}' bare decimal/numeric — DuckDB warns on any unqualified precision",
            snippet="data_type: ... 'decimal' ...",
            macro=f'data_type: "decimal({p},{s})"',
            support=SUPPORT_NATIVE,
            rule="contract-consistency",
            dialects=("duckdb",),
        )


@dataclass(frozen=True)
class AggPrecisionIssue:
    sql_path: Path
    line: int
    alias: str
    expr: str

    def finding(self) -> Finding:
        return Finding(
            file=self.sql_path,
            line=self.line,
            kind=f"uncast aggregate feeding decimal contract column '{self.alias}'",
            snippet=f", {self.expr} ... AS {self.alias}",
            macro=_safe_cast_numeric_expr(_canonical_agg_expr(self.expr)),
            support=SUPPORT_NATIVE,
            rule="contract-consistency",
            dialects=("duckdb",),
        )


# Matches an embedded `{% if target.type == '...' %}A{% else %}B{% endif %}`
# ternary anywhere inside an aggregate expr (e.g. median_fuel_price's
# `round({% if target.type == 'bigquery' %}approx_quantiles(...)[offset(50)]
# {% else %}median(...){% endif %}, 3)`).
AGG_TERNARY_SPLIT_PATTERN = re.compile(
    r"^(?P<prefix>.*?)\{%-?\s*if\s+(?P<cond>target\.type\s*==\s*'[^']*')\s*-?%\}"
    r"(?P<a>.*?)\{%-?\s*else\s*-?%\}(?P<b>.*?)\{%-?\s*endif\s*-?%\}(?P<suffix>.*)$",
    re.DOTALL,
)


def _safe_cast_numeric_expr(expr: str) -> str:
    """Build the `dbt.safe_cast(<expr>, api.Column.translate_type('numeric'))`
    expression for `expr`.

    Went through three shapes before landing here, each wrong for a reason
    only found by actually compiling/running, not by reading the generated
    Jinja:

    1. `CAST(expr AS DECIMAL(p, s))`, an explicit precision/scale literal —
       looked safest on paper (verified portable syntax, sqlglot bigquery ->
       duckdb/trino, `DECIMAL_PRECISION_RULE` in rules.py, task 7.8), but a
       real `dbt run --target duckdb` on `agg_daily_fuel` (a **microbatch**
       incremental model) failed with DuckDB's `Parameterized types are not
       allowed in CAST expressions`. Root-caused (verified empirically, not
       assumed): a plain `CAST(... AS DECIMAL(18, 3))` works fine standalone
       *and* inside a plain `MERGE` in raw DuckDB — the failure is specific to
       dbt-duckdb's microbatch materialization, which filters the batch
       window with bind parameters (`WHERE event_time BETWEEN ? AND ?`).
       DuckDB's binder rejects a *parameterized* CAST target type
       (`DECIMAL(p, s)`) anywhere in a query executed as a prepared statement
       with bind parameters present — a real DuckDB restriction on prepared
       statements, not something fixable by changing where/how the CAST is
       written in the SQL text.
    2. `dbt.safe_cast(expr, api.Column.translate_type('numeric'))` — a bare,
       non-parameterized `NUMERIC` (no precision/scale token at all), so it
       has no parameterized-type-in-prepared-statement conflict — this is
       what actually works end to end on both targets, including the
       microbatch model. Its only downside is DuckDB's own "Detected columns
       with numeric type and unspecified precision/scale" *warning*
       (informational, non-blocking, same class already present for
       pre-existing, unrelated columns in this repo — `latitude`/`longitude`/
       `fuel_price` on `main` — not something this fix introduces as a new
       failure mode). The contract's own `data_type: decimal(18,3)` (a
       `CREATE TABLE` DDL type, not a CAST inside the SELECT — a completely
       different code path, not subject to the prepared-statement
       restriction) still gives the materialized column its real, qualified
       precision regardless of this warning.
    3. An embedded `target.type` ternary (median_fuel_price's
       approx_quantiles/median branch) can't be passed through as the
       `safe_cast` string argument's raw content: `{% if %}`/`{% endif %}`
       markers inside an already-open Jinja string literal are inert text to
       Jinja's lexer, not control flow. `dbt compile` on both `duckdb` and
       `dev` rendered the literal, unevaluated text
       `{% if target.type == 'bigquery' %}...` straight into the SQL — not
       valid SQL on either adapter. Fixed the same way regardless of which
       cast shape wraps each branch: hoist the ternary to wrap two whole
       `safe_cast(...)` calls, one per branch, since the two branches select
       *different underlying SQL* (`approx_quantiles(...)[offset(50)]` vs.
       `median(...)`), not just a different cast."""

    def _cast(e: str) -> str:
        return f"{{{{ dbt.safe_cast('{e}', api.Column.translate_type('numeric')) }}}}"

    split = AGG_TERNARY_SPLIT_PATTERN.match(expr)
    if not split:
        return _cast(expr)
    a_expr = f"{split.group('prefix')}{split.group('a')}{split.group('suffix')}"
    b_expr = f"{split.group('prefix')}{split.group('b')}{split.group('suffix')}"
    return f"{{% if {split.group('cond')} %}}{_cast(a_expr)}{{% else %}}{_cast(b_expr)}{{% endif %}}"


def _canonical_agg_expr(expr: str) -> str:
    """Strip a stale `target.type == 'bigquery'` ternary (the superseded
    duckdb-only-cast fixed form) back down to its bare BigQuery-branch
    expression, so re-fixing an already-once-fixed file produces a single
    safe_cast(...) wrap around the original aggregate, not a safe_cast(...)
    wrapped around a leftover ternary. A never-fixed expression doesn't match
    the stale pattern and passes through unchanged."""
    stale_match = STALE_TERNARY_DECIMAL_CAST_PATTERN.match(expr.strip())
    return stale_match.group("bq").strip() if stale_match else expr


def _agg_expr_already_fixed(expr: str) -> bool:
    """Whether `expr` is already the canonical `CAST(... AS DECIMAL(p,s))`
    form (see `_safe_cast_numeric_expr`) — checked per-branch for an embedded
    ternary (median), since a half-fixed ternary (one branch cast, the other
    still raw — the old, superseded shape `_canonical_agg_expr` upgrades)
    must NOT be treated as already fixed."""
    stripped = expr.strip()
    split = AGG_TERNARY_SPLIT_PATTERN.match(stripped)
    if split:
        return bool(DECIMAL_CAST_WRAPPED_PATTERN.match(split.group("a").strip())) and bool(
            DECIMAL_CAST_WRAPPED_PATTERN.match(split.group("b").strip())
        )
    return bool(DECIMAL_CAST_WRAPPED_PATTERN.match(stripped))


def _yml_for_sql(sql_path: Path) -> Path | None:
    """The `.yml`/`.yaml` file declaring this model's contract. Usually
    same-stem (`foo.sql` -> `foo.yml`), but this repo also uses a
    `_<model>__model.yml` naming convention in places (e.g.
    `_agg_daily_fuel__model.yml` for `agg_daily_fuel.sql`) — same-stem is
    tried first (cheap, no false positives), then every `.yml`/`.yaml` in the
    same directory is checked for a `- name: <model>` declaration."""
    same_stem = sql_path.with_suffix(".yml")
    if same_stem.exists():
        return same_stem
    model_name = sql_path.stem
    name_pattern = re.compile(r"^[ \t]*-\s*name:\s*" + re.escape(model_name) + r"\s*$", re.MULTILINE)
    for candidate in sql_path.parent.glob("*.y*ml"):
        if name_pattern.search(candidate.read_text(encoding="utf-8")):
            return candidate
    return None


# Plain, or in the DuckDB branch of a ternary: `decimal` for another target says nothing here.
DECIMAL_TYPE_MENTIONED_PATTERN = re.compile(
    r"data_type:[ \t]*(?:['\"]?(?:decimal|numeric)\b|\"[^\"\n]*'(?:decimal|numeric)\b[^']*'\s+if\s+target\.type\s*==\s*'duckdb')",
    re.IGNORECASE,
)


def _decimal_columns(yml_text: str) -> set[str]:
    """Every column whose `data_type:` mentions decimal/numeric at all,
    qualified with precision or not — used by the SQL-side checks
    (passthrough/avg/no-alias), which care whether a column is decimal-typed
    at all, not whether its contract literal still needs qualifying (that's
    `_needs_default_precision`'s narrower, duckdb-branch-specific concern)."""
    return {
        m.group("col")
        for m in CONTRACT_COLUMN_BLOCK_PATTERN.finditer(yml_text)
        if DECIMAL_TYPE_MENTIONED_PATTERN.search(m.group("body"))
    }


def _needs_default_precision(yml_text: str, alias: str) -> bool:
    """Whether this column's `target.type == 'duckdb'` contract branch is
    still the bare `'decimal'`/`'numeric'` keyword (no precision/scale)."""
    block_match = re.search(
        r"^[ \t]*-\s*name:\s*" + re.escape(alias) + r"\s*\n(?:(?!^[ \t]*-\s*name:).)*",
        yml_text,
        re.MULTILINE | re.DOTALL,
    )
    if not block_match:
        return False
    return bool(DUCKDB_BRANCH_DECIMAL_TOKEN_PATTERN.search(block_match.group(0)))


def _macro_explicit_decimal_precisions(
    macros_dir: Path, text_overrides: dict[Path, str] | None = None
) -> dict[str, tuple[str, str]]:
    """macro name -> (p, s) for every macro whose body casts to an explicit
    DECIMAL(p, s) anywhere (e.g. DECIMAL_DIVISION_RULE's fixed-up output).
    Checks `text_overrides` first so a macro fixed earlier in the same `fix`
    pass (e.g. rules.py's DECIMAL_DIVISION_RULE on format_coordinate.sql,
    still only in memory, not yet written to disk) is seen immediately —
    without this, a single `fix --yes` pass can't detect precision drift
    against a macro it just fixed in the same run, requiring a second pass
    that (with certain interleavings) produces incorrect results (confirmed:
    a duckdb-branch default-precision fix from pass 1 got overwritten by an
    incorrect bigquery-branch precision-drift fix in pass 2, because by then
    the duckdb branch was no longer bare and the bigquery branch still was)."""
    text_overrides = text_overrides or {}
    precisions: dict[str, tuple[str, str]] = {}
    for macro_file in macros_dir.rglob("*.sql"):
        text = text_overrides.get(macro_file, macro_file.read_text(encoding="utf-8"))
        for m in re.finditer(r"\{%-?\s*macro\s+(?P<name>\w+)\(.*?\)\s*-?%\}", text):
            body_start = m.end()
            end_match = re.search(r"\{%-?\s*endmacro\s*-?%\}", text[body_start:])
            body = text[body_start : body_start + end_match.start()] if end_match else text[body_start:]
            cast_match = EXPLICIT_DECIMAL_CAST_PATTERN.search(body)
            if cast_match:
                precisions[m.group("name")] = (cast_match.group("p"), cast_match.group("s"))
    return precisions


def check_model_pair(
    sql_path: Path,
    macros_dir: Path,
    text_overrides: dict[Path, str] | None = None,
) -> tuple[list[BarePassthroughIssue], list[PrecisionDriftIssue], list[AggPrecisionIssue], list[DefaultPrecisionIssue]]:
    """`text_overrides` lets a caller pass in-memory pending text for a path
    (e.g. rules.py's Scanner.fix_all's not-yet-written-to-disk output) instead
    of this function reading a stale on-disk copy — without it, running both
    fix passes back-to-back and writing their results separately can have one
    pass's write clobber the other's, since each would otherwise compute its
    diff against the same stale original."""
    text_overrides = text_overrides or {}
    yml_path = _yml_for_sql(sql_path)
    if yml_path is None:
        return [], [], [], []
    yml_text = text_overrides.get(yml_path, yml_path.read_text(encoding="utf-8"))
    decimal_columns = _decimal_columns(yml_text)
    if not decimal_columns:
        return [], [], [], []

    sql_text = text_overrides.get(sql_path, sql_path.read_text(encoding="utf-8"))
    macro_precisions = _macro_explicit_decimal_precisions(macros_dir, text_overrides)
    passthroughs: list[BarePassthroughIssue] = []
    drifts: list[PrecisionDriftIssue] = []
    agg_issues: list[AggPrecisionIssue] = []

    for m in OUTPUT_COLUMN_PATTERN.finditer(sql_text):
        alias = m.group("alias")
        if alias not in decimal_columns:
            continue
        expr = m.group("expr").strip()
        lineno = sql_text.count("\n", 0, m.start()) + 1

        if BARE_IDENTIFIER_PATTERN.match(expr):
            passthroughs.append(BarePassthroughIssue(sql_path=sql_path, line=lineno, alias=alias, expr=expr))
            continue

        if AGG_CALL_PATTERN.search(expr) and not _agg_expr_already_fixed(expr):
            agg_issues.append(AggPrecisionIssue(sql_path=sql_path, line=lineno, alias=alias, expr=expr))
            continue

        macro_call = MACRO_CALL_PATTERN.search(expr)
        if not macro_call:
            continue
        precision = macro_precisions.get(macro_call.group("macro"))
        if not precision:
            continue
        p, s = precision
        if not _needs_default_precision(yml_text, alias):
            continue  # duckdb branch already qualified (with this or another precision)
        drifts.append(
            PrecisionDriftIssue(
                yml_path=yml_path,
                sql_line=lineno,
                alias=alias,
                macro_name=macro_call.group("macro"),
                precision=p,
                scale=s,
            )
        )

    cte_names = {m.group("cte") for m in CTE_NAME_PATTERN.finditer(sql_text)}
    for m in NO_ALIAS_PASSTHROUGH_PATTERN.finditer(sql_text):
        alias = m.group("alias")
        qualifier = m.group("qualifier")
        if alias not in decimal_columns or qualifier in cte_names:
            continue
        expr = f"{qualifier}.{alias}"
        lineno = sql_text.count("\n", 0, m.start()) + 1
        passthroughs.append(BarePassthroughIssue(sql_path=sql_path, line=lineno, alias=alias, expr=expr))

    # Every decimal_columns entry whose duckdb branch is still bare and isn't
    # already getting a more specific precision from `drifts` gets DuckDB's
    # own default (18,3) — DuckDB warns on *any* unqualified decimal/numeric
    # contract column, independent of whether checks 1-3 already fixed the
    # underlying SQL.
    drift_aliases = {d.alias for d in drifts}
    default_issues = [
        DefaultPrecisionIssue(yml_path=yml_path, alias=alias)
        for alias in sorted(decimal_columns - drift_aliases)
        if _needs_default_precision(yml_text, alias)
    ]

    return passthroughs, drifts, agg_issues, default_issues


def collect(
    sql_paths: list[Path], macros_dir: Path, text_overrides: dict[Path, str] | None = None
) -> list[Finding]:
    findings: list[Finding] = []
    for sql_path in sql_paths:
        passthroughs, drifts, agg_issues, default_issues = check_model_pair(sql_path, macros_dir, text_overrides)
        findings.extend(p.finding() for p in passthroughs)
        findings.extend(d.finding() for d in drifts)
        findings.extend(a.finding() for a in agg_issues)
        findings.extend(d.finding() for d in default_issues)
    return findings


def _fix_bare_passthrough(sql_text: str, issue: BarePassthroughIssue) -> str:
    replacement_expr = f"{{{{ dbt.safe_cast('{issue.expr}', 'decimal') }}}}"

    aliased_pattern = re.compile(
        r",\s*" + re.escape(issue.expr) + r"\s*\n?\s*AS\s+" + re.escape(issue.alias) + r"\b",
        re.IGNORECASE,
    )
    if aliased_pattern.search(sql_text):
        return aliased_pattern.sub(lambda m: m.group(0).replace(issue.expr, replacement_expr, 1), sql_text, count=1)

    # No `AS <alias>` in the source (the implicit output name is the
    # expression's own last dot-segment) — wrapping in `{{ dbt.safe_cast(...)
    # }}` loses that implicit naming (a Jinja macro call has no implicit SQL
    # column name), so the replacement adds an explicit `AS <alias>` to
    # preserve it.
    no_alias_pattern = re.compile(
        r",\s*" + re.escape(issue.expr) + r"\s*\n(?!\s*AS\b)",
        re.IGNORECASE,
    )
    return no_alias_pattern.sub(lambda m: f", {replacement_expr} AS {issue.alias}\n", sql_text, count=1)


def _fix_precision_drift(yml_text: str, issue: PrecisionDriftIssue) -> str:
    def _sub(m: re.Match) -> str:
        return DUCKDB_BRANCH_DECIMAL_TOKEN_PATTERN.sub(
            lambda dm: f"'{dm.group('type')}({issue.precision},{issue.scale})'",
            m.group(0),
            count=1,
        )

    pattern = re.compile(
        r"^[ \t]*-\s*name:\s*" + re.escape(issue.alias) + r"\s*\n(?:(?!^[ \t]*-\s*name:).)*",
        re.MULTILINE | re.DOTALL,
    )
    return pattern.sub(_sub, yml_text, count=1)


def _fix_avg_precision(sql_text: str, issue: AggPrecisionIssue) -> str:
    # `dbt.safe_cast(expr, api.Column.translate_type('numeric'))`, applied
    # unconditionally (no top-level `target.type` ternary needed for
    # avg/min/max): a real `dbt build --target dev` run confirmed BigQuery
    # needs the cast too (`ROUND(AVG(FLOAT64), 3)` doesn't auto-promote to
    # the contract's `NUMERIC`), same as DuckDB — so there's no dialect where
    # the expression can safely stay uncast. `translate_type('numeric')` (not
    # a hardcoded `DECIMAL(p, s)`) renders each adapter's own native
    # NUMERIC/DECIMAL default, matching the mechanism this tool already
    # trusts for `float64` (CAST_TYPE_CANDIDATES, constants.py) and documented
    # at https://docs.getdbt.com/reference/dbt-jinja-functions/cross-database-macros#safe_cast.
    # `_canonical_agg_expr` strips a stale, already-once-fixed
    # `target.type == 'bigquery'`-ternary wrapper back to the bare aggregate
    # first, so re-running `fix` on an already-fixed file upgrades it cleanly
    # instead of nesting a new wrap around the old one. `_safe_cast_numeric_expr`
    # then hoists median's *own*, different embedded ternary (approx_quantiles
    # vs. median) to wrap two whole safe_cast(...) calls rather than passing
    # it through as string content — see that function's docstring.
    canonical_expr = _canonical_agg_expr(issue.expr)
    pattern = re.compile(
        r",\s*" + re.escape(issue.expr) + r"\s*\n?\s*AS\s+" + re.escape(issue.alias) + r"\b",
        re.IGNORECASE,
    )
    replacement_expr = _safe_cast_numeric_expr(canonical_expr)
    return pattern.sub(lambda m: m.group(0).replace(issue.expr, replacement_expr, 1), sql_text, count=1)


def _fix_default_precision(yml_text: str, issue: DefaultPrecisionIssue) -> str:
    p, s = DEFAULT_DECIMAL_PRECISION

    def _sub(m: re.Match) -> str:
        return DUCKDB_BRANCH_DECIMAL_TOKEN_PATTERN.sub(
            lambda dm: f"'{dm.group('type')}({p},{s})'",
            m.group(0),
            count=1,
        )

    pattern = re.compile(
        r"^[ \t]*-\s*name:\s*" + re.escape(issue.alias) + r"\s*\n(?:(?!^[ \t]*-\s*name:).)*",
        re.MULTILINE | re.DOTALL,
    )
    return pattern.sub(_sub, yml_text, count=1)


def apply_fixes(
    sql_paths: list[Path], macros_dir: Path, text_overrides: dict[Path, str] | None = None
) -> list[tuple[Path, str, str]]:
    """Returns (path, original_text, updated_text) for every changed file
    (a .sql passthrough/avg-precision fix, or a .yml precision-drift/default
    fix). `original_text` reflects `text_overrides` when given, so a caller
    composing this with another fix pass's not-yet-written output gets a
    correct diff against that pending state, not stale disk content."""
    text_overrides = text_overrides or {}
    originals: dict[Path, str] = {}
    current: dict[Path, str] = {}

    for sql_path in sql_paths:
        passthroughs, drifts, agg_issues, default_issues = check_model_pair(sql_path, macros_dir, text_overrides)
        if passthroughs or agg_issues:
            text = current.get(sql_path, text_overrides.get(sql_path, sql_path.read_text(encoding="utf-8")))
            originals.setdefault(sql_path, text)
            for issue in passthroughs:
                text = _fix_bare_passthrough(text, issue)
            for agg_issue in agg_issues:
                text = _fix_avg_precision(text, agg_issue)
            current[sql_path] = text
        for drift_issue in drifts:
            text = current.get(
                drift_issue.yml_path,
                text_overrides.get(drift_issue.yml_path, drift_issue.yml_path.read_text(encoding="utf-8")),
            )
            originals.setdefault(drift_issue.yml_path, text)
            current[drift_issue.yml_path] = _fix_precision_drift(text, drift_issue)
        for default_issue in default_issues:
            text = current.get(
                default_issue.yml_path,
                text_overrides.get(default_issue.yml_path, default_issue.yml_path.read_text(encoding="utf-8")),
            )
            originals.setdefault(default_issue.yml_path, text)
            current[default_issue.yml_path] = _fix_default_precision(text, default_issue)

    return [(path, originals[path], text) for path, text in current.items() if text != originals[path]]
