"""Concrete Rule instances and builders.

Most rules (including build_cast_rule/build_sql_rules) are static — every
CAST_TYPE_CANDIDATES entry is a single, trustworthy macro/translate_type call,
no probing or ternary needed. `float64` maps to `api.Column.translate_type
('numeric')` rather than `dbt.type_float()`/`dbt.type_numeric()` — see the
comment on CAST_TYPE_CANDIDATES (constants.py) and
docs/cross_database_portability_learnings.md for the measured reasoning.

Only contract `data_type:`/seed `column_types:` rewrites
(build_contract_data_type_rule/build_seed_column_type_rule) still need probed
literals built per `--target`/`--hybrid` invocation: properties.yml/seed yml
can't use the dbt.* macro namespace at all, so there's no macro-only fix
available there.
"""

from __future__ import annotations

import re

from dbt_portable.constants import (
    BIGQUERY_MACRO_AVAILABLE_NO_AUTOFIX,
    CAST_TYPE_CANDIDATES,
    SUPPORT_FORMULA_REWRITE,
    SUPPORT_MANUAL,
    SUPPORT_SQLGLOT_FALLBACK,
    SUPPORT_TARGET_TERNARY,
)
from dbt_portable.rules_base import ConcatRule, RegexRule, Rule
from dbt_portable.text_helpers import format_macro_arg, transpile_to_duckdb

BACKTICK_IDENTIFIER_RULE = RegexRule(
    # BigQuery uses backticks to quote identifiers that collide with reserved
    # words/keywords (`` `type` ``, `` `source` ``); DuckDB (and most other
    # adapters) use double quotes for that, and backtick-quoted identifiers are a
    # hard parser error there ("syntax error at or near \"`\""). `adapter.quote()`
    # is dbt's own adapter-aware identifier-quoting function (not one of the 34
    # cross-database macros, but part of the public Jinja context) — it emits the
    # right quote character per adapter automatically. Runs before the cast rule so
    # a backtick-quoted cast() argument becomes a `{{ ... }}` block that
    # format_macro_arg correctly unwraps instead of re-quoting.
    pattern=re.compile(r"`(?P<ident>[A-Za-z_][A-Za-z0-9_]*)`"),
    kind="`identifier`",
    describe=lambda m: f"adapter.quote('{m.group('ident')}')",
)


def _with_boolean_alias(types: dict[str, str]) -> dict[str, str]:
    """BigQuery's literal type name is `bool`, but raw SQL sometimes spells casts
    `as boolean` — same probed literal, just matched under an extra pattern key."""
    out = dict(types)
    if "bool" in out:
        out["boolean"] = out["bool"]
    return out


def _target_ternary(target_type: str, bq_type: str, target_dialect: str, hybrid: bool = True, wrap: bool = True) -> str:
    """Single source of truth for every `target.type` ternary this module emits —
    bare Jinja expression form (`wrap=False`, used inline inside an already-open
    `{{ ... }}` block, e.g. a macro argument) or a standalone quoted-Jinja-string
    form (`wrap=True`, used as a YAML scalar value: `data_type: "{{ ... }}"`).
    `hybrid=False` drops the BigQuery side entirely (a one-way cutover) — only
    meaningful for `wrap=True` call sites (contract/seed YAML); cast/macro-call
    sites in raw .sql always pass `hybrid=True`, since dropping BigQuery support
    there would break the `dev` target outright, not just opt out of a ternary.
    """
    ternary = f"'{target_type}' if target.type == '{target_dialect}' else '{bq_type}'" if hybrid else f"'{target_type}'"
    return f'"{{{{ {ternary} }}}}"' if wrap else f"({ternary})"


# `(?<![A-Za-z_])` blocks matching "cast(" as a bare substring of a longer
# identifier — critically BigQuery's own native `SAFE_CAST(x AS type)`
# function (a real BigQuery builtin, distinct from dbt's `dbt.safe_cast()`
# macro, and not translatable 1:1 to every adapter — DuckDB has no `SAFE_CAST`
# keyword at all, only `TRY_CAST`). Without this guard, the plain `cast\(...\)`
# pattern matches the "cast(...)" tail of "safe_cast(...)" too, and the
# rewrite would prepend `dbt.safe_cast(...)` after the literal "safe_" already
# there, producing a corrupted `safe_dbt.safe_cast(...)`. The `(?:safe_)?`
# prefix is matched (not blocked) explicitly instead: both `cast(x as int64)`
# and `safe_cast(x as int64)` are equally rewritten to `dbt.safe_cast(...)` —
# dbt's macro already has null-on-failure semantics, so both source forms
# collapse to the same portable output, and neither prefix survives verbatim.
BARE_CAST_PATTERN = r"(?<![A-Za-z_])(?:safe_)?cast\("


def build_cast_rule() -> Rule:
    """Raw `cast(x as string)`/`safe_cast(x as int64)`/etc. found in .sql source,
    rewritten to the single documented macro/translate_type call for that
    abstract type (CAST_TYPE_CANDIDATES) — no ternary, no probing needed, since
    every candidate (including `float64` -> `api.Column.translate_type
    ('numeric')`) is trustworthy as-is."""
    candidates = _with_boolean_alias(CAST_TYPE_CANDIDATES)

    return RegexRule(
        pattern=re.compile(
            BARE_CAST_PATTERN + r"\s*(?P<expr>.+?)\s+as\s+(?P<type>" + "|".join(candidates) + r")\s*\)",
            re.IGNORECASE,
        ),
        kind=lambda m: f"cast(... as {m.group('type').lower()})",
        describe=lambda m: f"dbt.safe_cast({format_macro_arg(m.group('expr'))}, {candidates[m.group('type').lower()]})",
    )


STRAY_TYPE_FLOAT_RULE = RegexRule(
    # An already-applied `dbt.type_float()` call, found directly in .sql source
    # (not wrapped in a `cast(...)` — that's build_cast_rule). Looked like the
    # "correct" cross-database choice by name, but measured to lose precision on
    # DuckDB — rewritten to the same `api.Column.translate_type('numeric')` used
    # everywhere else `float64` appears (CAST_TYPE_CANDIDATES).
    pattern=re.compile(r"dbt\.type_float\(\)"),
    kind="dbt.type_float()",
    describe=lambda m: CAST_TYPE_CANDIDATES["float64"],
)


def _decimal_precision_replacement(m: re.Match) -> str:
    return f"{m.group('prefix')}DECIMAL({m.group('p')}, {m.group('s')})"


DECIMAL_PRECISION_RULE = RegexRule(
    # `cast(x as numeric(p,s))`/`cast(x as decimal(p,s))` — an explicit
    # precision/scale, which none of CAST_TYPE_CANDIDATES' bare-keyword macros
    # can express (dbt.type_numeric() hardcodes NUMERIC(28,6)). Verified via
    # sqlglot (bigquery -> duckdb/trino) rather than assumed: BigQuery's
    # `NUMERIC(p,s)` and `DECIMAL(p,s)` are synonyms that both transpile to the
    # literal `DECIMAL(p, s)` on both targets tested — a plain keyword
    # normalization, no macro needed. So this rewrites the type keyword only
    # (leaving `cast(`/`safe_cast(` as-is, unlike build_cast_rule, since no
    # macro call is needed here at all — `DECIMAL(p,s)` is already valid
    # BigQuery syntax and the correct target syntax simultaneously).
    pattern=re.compile(
        r"(?P<prefix>" + BARE_CAST_PATTERN + r"\s*.+?\s+as\s+)numeric\((?P<p>\d+)\s*,\s*(?P<s>\d+)\)",
        re.IGNORECASE,
    ),
    kind=lambda m: f"numeric({m.group('p')},{m.group('s')})",
    describe=lambda m: f"DECIMAL({m.group('p')}, {m.group('s')})",
    replacement=_decimal_precision_replacement,
)

# Generic, not tied to any specific file/macro: on DuckDB, `/` between a
# DECIMAL/NUMERIC-cast expression and a numeric literal always promotes the
# result to DOUBLE — verified empirically (`CAST(1.5 AS DECIMAL(18,3)) /
# 100000.0` -> DOUBLE, and even `DECIMAL / DECIMAL` -> DOUBLE; DuckDB's `/` is
# true division, like Python 3, regardless of operand types). Any
# `dbt.safe_cast(expr, 'decimal'|'numeric')`/`api.Column.translate_type
# ('numeric')` call immediately followed by `/ <literal>` silently loses the
# cast's precision on DuckDB, breaking any enforced contract declaring that
# column `decimal`/`numeric` — first found in `macros/format_coordinate.sql`,
# but detected/fixed here as the general pattern, not a one-off for that file.
#
# Fixed precision/scale `DECIMAL(18, 6)`, not derived from the matched
# divisor or probed per-column:
# - `18` matches the precision DuckDB already uses for the bare `decimal`
#   keyword elsewhere in this codebase (`CAST(x AS decimal)` -> `DECIMAL(18,3)`,
#   verified empirically) — reusing it keeps every `decimal`-contracted column
#   in this repo on the same precision, rather than introducing a second one.
# - `6` (not the bare-keyword default of `3`) is deliberately wider: this rule
#   fires on a division, and `macros/format_coordinate.sql`'s own case
#   (`raw_int / 100000.0`) needs 5 fractional digits just to preserve the
#   divisor's own scale — `3` would silently truncate that. `6` gives one
#   spare digit of headroom for any future divisor in the same shape without
#   needing a bigger rewrite, without going so wide it risks `DECIMAL(18,6)`
#   overflowing on a large pre-division value (18 total digits, 12 left of
#   the point, comfortably covers this repo's data).
# - This is a blunt, one-size-fits-all choice, not a per-column-measured
#   optimum (unlike CAST_TYPE_CANDIDATES, nothing here is probed against a
#   real compile) — acceptable because this rule only fires on the narrow
#   "cast-then-divide-by-literal" shape, not general decimal casts, so the
#   blast radius of a wrong scale is small and visible (contract fails loudly
#   at `dbt build` time, per SUPPORT_NATIVE's "no ternary needed" guarantee
#   not applying here — worth re-probing if a future case needs a different
#   scale).
def _decimal_division_duckdb_expr(m: re.Match) -> str:
    return f"CAST({m.group('cast')}{m.group('ws1')}{m.group('op')}{m.group('ws2')}{m.group('divisor')} AS DECIMAL(18, 6))"


DECIMAL_DIVISION_RULE = RegexRule(
    # Scoped to `target.type == 'duckdb'` only, like REGEXP_CONTAINS_RULE/
    # INITCAP_RULE/APPROX_QUANTILES_OFFSET_RULE above: BigQuery's own division
    # promotion semantics for DECIMAL/NUMERIC operands were never verified here
    # (no live BigQuery access to confirm), and the enforced contract's
    # BigQuery-side `data_type:` is left as bare `decimal` (unqualified
    # NUMERIC) by `contract_consistency.py`'s precision-drift fix — forcing an
    # explicit `NUMERIC(18,6)` on BigQuery too would risk a contract mismatch
    # there that's never been tested. Original BigQuery expression is kept
    # byte-for-byte verbatim; only the DuckDB branch gets the DECIMAL(18,6)
    # recast.
    pattern=re.compile(
        r"(?<!CAST\()(?P<cast>\{\{\s*dbt\.safe_cast\([^{}]*?,\s*"
        r"(?:'decimal'|'numeric'|api\.Column\.translate_type\(['\"]numeric['\"]\))\s*\)\s*\}\})"
        r"(?P<ws1>\s*)(?P<op>/)(?P<ws2>\s*)(?P<divisor>[\d.]+)",
    ),
    kind="decimal cast immediately divided (DuckDB promotes / to DOUBLE)",
    describe=lambda m: (
        "{% if target.type == 'bigquery' %}...{% else %}" + _decimal_division_duckdb_expr(m) + "{% endif %}"
    ),
    replacement=lambda m: (
        "{% if target.type == 'bigquery' %}"
        f"{m.group('cast')}{m.group('ws1')}{m.group('op')}{m.group('ws2')}{m.group('divisor')}"
        "{% else %}"
        f"{_decimal_division_duckdb_expr(m)}"
        "{% endif %}"
    ),
    support=SUPPORT_TARGET_TERNARY,
    idempotent_marker="target.type == 'bigquery'",
    # Generous headroom, not a tight fit: another rule may wrap this
    # `target.type == 'bigquery'` ternary inside further Jinja (e.g. a macro
    # call argument), pushing the marker further from the match than a
    # narrow lookbehind would catch — a false miss here re-flags an
    # already-fixed occurrence as new and re-applies the rewrite, nesting
    # ternaries on a second `fix` run instead of converging.
    lookbehind=150,
)

BIGNUMERIC_MANUAL_RULE = RegexRule(
    # `cast(x as bignumeric(p,s))` — no reliable transpile found: sqlglot's
    # bigquery->duckdb BIGNUMERIC handling is broken (confirmed empirically:
    # `CAST(x AS BIGNUMERIC(20,4))` transpiles to the invalid
    # `CAST(x AS DECIMAL(38, 5)(20, 4))`), and DuckDB's DECIMAL precision caps
    # at 38 vs. BigQuery's BIGNUMERIC going up to ~76 — a real range mismatch
    # a human needs to resolve, not a mechanical rewrite.
    pattern=re.compile(BARE_CAST_PATTERN + r"\s*.+?\s+as\s+bignumeric\(\d+\s*,\s*\d+\)\)", re.IGNORECASE),
    kind="bignumeric(p,s)",
    describe=lambda m: (
        "no reliable transpile — sqlglot's bigquery->duckdb BIGNUMERIC handling produces invalid SQL, "
        "and BigQuery's BIGNUMERIC precision range exceeds DuckDB's DECIMAL(38,*) cap; resolve manually"
    ),
    support=SUPPORT_MANUAL,
    fixable=False,
)


def _double_quoted_literal_already_fixed(text: str, m: re.Match) -> bool:
    window = text[max(0, m.start() - 200) : m.start()]
    # Two independent sources of already-fixed text can precede this match:
    # escape_single_quotes(...)'s own prior rewrite, and a CONCAT fix's quoted SQL
    # string-literal arguments (e.g. `dbt.concat([..., "'_'", ...])`) — a double-quoted
    # arg containing an apostrophe-delimited SQL literal looks identical to a raw
    # BigQuery double-quoted literal, but is already portable Jinja, not SQL.
    return "dbt.escape_single_quotes(" in window or "dbt.concat(" in window


DOUBLE_QUOTED_LITERAL_RULE = RegexRule(
    # Double-quoted string literal containing an apostrophe elsewhere in the string,
    # e.g. "Côte-d'Or" — BigQuery accepts double quotes for strings, most other
    # warehouses (DuckDB, Trino) treat double quotes as identifiers, not literals.
    pattern=re.compile(r"\"([^\"\n]*'[^\"\n]*)\""),
    kind="double-quoted string literal",
    describe=lambda m: f'dbt.escape_single_quotes("{m.group(1)}")',
    replacement=lambda m: f"'{{{{ dbt.escape_single_quotes(\"{m.group(1)}\") }}}}'",
    already_fixed=_double_quoted_literal_already_fixed,
)

DATEDIFF_RULE = RegexRule(
    # BigQuery DATE_DIFF(a, b, part) / DATETIME_DIFF(a, b, part) / TIMESTAMP_DIFF(a, b,
    # part) all compute `a - b` in `part` units. dbt's cross-database
    # dbt.datediff(first_date, second_date, datepart) macro computes
    # `second_date - first_date`, so the first two arguments are swapped in `describe`.
    pattern=re.compile(
        r"(?:date|datetime|timestamp)_diff\(\s*(?P<a>.+?)\s*,\s*(?P<b>.+?)\s*,\s*(?P<part>\w+)\s*\)",
        re.IGNORECASE,
    ),
    kind="date_diff(...)",
    describe=lambda m: (
        f"dbt.datediff({format_macro_arg(m.group('b'))}, {format_macro_arg(m.group('a'))}, "
        f"{format_macro_arg(m.group('part'))})"
    ),
)

DATEADD_RULE = RegexRule(
    # BigQuery DATE_ADD(date, INTERVAL n unit) / DATE_SUB(date, INTERVAL n unit). Both
    # have a native macro: dbt.dateadd(datepart, interval, from_date) accepts a
    # negative interval, so DATE_SUB negates n.
    pattern=re.compile(
        r"date_(?P<sign>add|sub)\(\s*(?P<date>.+?)\s*,\s*INTERVAL\s+(?P<n>-?\d+)\s+(?P<part>\w+)\s*\)",
        re.IGNORECASE,
    ),
    kind=lambda m: f"date_{m.group('sign').lower()}(...)",
    describe=lambda m: (
        f"dbt.dateadd({format_macro_arg(m.group('part'))}, "
        f"{-int(m.group('n')) if m.group('sign').lower() == 'sub' else int(m.group('n'))}, "
        f"{format_macro_arg(m.group('date'))})"
    ),
)

REGEXP_CONTAINS_RULE = RegexRule(
    # BigQuery REGEXP_CONTAINS(value, regexp) — no dbt macro covers regex matching, so
    # the BigQuery expression is kept verbatim for that adapter and a sqlglot-
    # transpiled DuckDB expression is used otherwise (see design.md decision 11).
    # Captures a quoted (optionally raw-string `r'...'`) pattern as the second argument
    # so the non-greedy first argument doesn't swallow commas inside nested calls, e.g.
    # REGEXP_CONTAINS(upper(x.y), r'^(A|B)').
    pattern=re.compile(
        r"REGEXP_CONTAINS\(\s*(?P<value>.+?)\s*,\s*(?P<pattern>r?'(?:[^'\\]|\\.)*')\s*\)",
        re.IGNORECASE,
    ),
    kind="REGEXP_CONTAINS(...)",
    describe=lambda m: (
        "{% if target.type == 'bigquery' %}...{% else %}<sqlglot-transpiled expression>{% endif %}"
    ),
    replacement=lambda m: (
        "{% if target.type == 'bigquery' %}"
        f"{m.group(0)}"
        "{% else %}"
        f"{transpile_to_duckdb(m.group(0))}"
        "{% endif %}"
    ),
    support=SUPPORT_SQLGLOT_FALLBACK,
    idempotent_marker="target.type == 'bigquery'",
    # Generous headroom, not a tight fit: another rule may wrap this
    # `target.type == 'bigquery'` ternary inside further Jinja (e.g. a macro
    # call argument), pushing the marker further from the match than a
    # narrow lookbehind would catch — a false miss here re-flags an
    # already-fixed occurrence as new and re-applies the rewrite, nesting
    # ternaries on a second `fix` run instead of converging.
    lookbehind=150,
)

INITCAP_RULE = RegexRule(
    # BigQuery INITCAP(expr) — no dbt cross-database macro covers title-casing (not
    # one of the 34 documented macros), and DuckDB has no native INITCAP function
    # (confirmed: "Catalog Error: Scalar Function with name initcap does not
    # exist!"). Same treatment as REGEXP_CONTAINS_RULE above: keep the BigQuery
    # call verbatim for that adapter, sqlglot-transpile for everything else
    # (verified `sqlglot.transpile("SELECT INITCAP(x)", read="bigquery",
    # write="duckdb")` produces a working REGEXP_EXTRACT_ALL/LIST_TRANSFORM
    # expression with equivalent semantics).
    pattern=re.compile(r"(?<!dbt\.)\bINITCAP\(\s*(?P<expr>.+?)\s*\)", re.IGNORECASE),
    kind="INITCAP(...)",
    describe=lambda m: (
        "{% if target.type == 'bigquery' %}...{% else %}<sqlglot-transpiled expression>{% endif %}"
    ),
    replacement=lambda m: (
        "{% if target.type == 'bigquery' %}"
        f"{m.group(0)}"
        "{% else %}"
        f"{transpile_to_duckdb(m.group(0))}"
        "{% endif %}"
    ),
    support=SUPPORT_SQLGLOT_FALLBACK,
    idempotent_marker="target.type == 'bigquery'",
    # Generous headroom, not a tight fit: another rule may wrap this
    # `target.type == 'bigquery'` ternary inside further Jinja (e.g. a macro
    # call argument), pushing the marker further from the match than a
    # narrow lookbehind would catch — a false miss here re-flags an
    # already-fixed occurrence as new and re-applies the rewrite, nesting
    # ternaries on a second `fix` run instead of converging.
    lookbehind=150,
)

STALE_APPROX_QUANTILE_MEDIAN_RULE = RegexRule(
    # A model may already have gone through an *older* version of
    # APPROX_QUANTILES_OFFSET_RULE's fix, before it special-cased the median
    # (fraction 0.5) case — leaving `approx_quantile(expr, 0.5)` sitting
    # inside an already-committed `{% if target.type == 'bigquery' %}...{%
    # else %}...{% endif %}` wrapper. APPROX_QUANTILES_OFFSET_RULE's own
    # idempotent_marker correctly treats that wrapper as "already fixed" and
    # won't touch it (rewriting from scratch would nest a second `{% if %}`
    # inside the existing one) — this rule targets just the stale inner
    # expression instead, upgrading it in place to `median(expr)` without
    # touching the surrounding ternary.
    pattern=re.compile(r"(?<!dbt\.)\bapprox_quantile\(\s*(?P<expr>[^,()]+?)\s*,\s*0\.5\s*\)", re.IGNORECASE),
    kind="approx_quantile(expr, 0.5) (stale — DuckDB approx_quantile on DECIMAL is unreliable)",
    describe=lambda m: f"median({m.group('expr')})",
    replacement=lambda m: f"median({m.group('expr')})",
)


def _approx_quantile_duckdb_expr(m: re.Match) -> str:
    fraction = int(m.group("k")) / int(m.group("n"))
    if fraction == 0.5:
        return f"median({m.group('expr')})"
    return f"approx_quantile({m.group('expr')}, {fraction})"


APPROX_QUANTILES_OFFSET_RULE = RegexRule(
    # BigQuery APPROX_QUANTILES(expr, n)[OFFSET(k)] — no dbt cross-database macro
    # covers this (not one of the 34 documented macros). sqlglot parses it
    # correctly (ApproxQuantiles wrapped in a Bracket/offset node — verified via
    # sqlglot.parse_one(..., read='bigquery')) but its DuckDB generator has no
    # transform rule for that node shape: transpiling emits
    # `APPROX_QUANTILE(x, [0, 0.01, ..., 1])[51]` — DuckDB's approx_quantile(x, pos)
    # takes a single fraction (per DuckDB's own Approximate Aggregates docs), not an
    # array, so that output asks for 101 quantiles and then mis-indexes into them
    # (index 51 of a 0..100 array is the 99th percentile, not the 50th). A known
    # generation-coverage gap for this dialect pair, not a parsing bug — sqlglot is
    # not used here. BigQuery's APPROX_QUANTILES(expr, n) returns an (n+1)-element
    # array indexed 0..n, each slot i representing the i/n quantile, so OFFSET(k)
    # always means fraction = k/n — a plain arithmetic rewrite of the two numbers
    # already present in the match, not a hardcoded value. BigQuery's own
    # expression is kept verbatim (target.type ternary, like REGEXP_CONTAINS_RULE)
    # since APPROX_QUANTILES/OFFSET are valid there.
    #
    # DuckDB-side output is NOT always `approx_quantile(expr, fraction)`: verified
    # empirically (ad-hoc DECIMAL(18,3) table, DuckDB 1.10.1) that
    # `approx_quantile()` on a DECIMAL input returns a wrong *value* (not just the
    # wrong type — a 4-row table with true median 1.879 returned the integer 2),
    # a DuckDB T-Digest gap for DECIMAL inputs, not a documented limitation. When
    # the rewritten fraction is exactly the median (k/n == 0.5), this emits
    # DuckDB's exact `median(expr)` instead — verified to return the correct
    # value with the correct DECIMAL type, no cast needed. Every other fraction
    # still emits `approx_quantile(expr, fraction)`; no non-median quantile is
    # currently used in this repo, but the same DECIMAL-input correctness bug
    # would apply if one is added later — worth re-verifying against a real
    # DECIMAL-typed sample before trusting it, same as this rule was.
    pattern=re.compile(
        r"approx_quantiles\(\s*(?P<expr>[^,()]+?)\s*,\s*(?P<n>\d+)\s*\)\s*\[\s*offset\(\s*(?P<k>\d+)\s*\)\s*\]",
        re.IGNORECASE,
    ),
    kind="APPROX_QUANTILES(...)[OFFSET(...)]",
    describe=lambda m: (
        "{% if target.type == 'bigquery' %}...{% else %}" + _approx_quantile_duckdb_expr(m) + "{% endif %}"
    ),
    replacement=lambda m: (
        "{% if target.type == 'bigquery' %}"
        f"{m.group(0)}"
        "{% else %}"
        f"{_approx_quantile_duckdb_expr(m)}"
        "{% endif %}"
    ),
    support=SUPPORT_FORMULA_REWRITE,
    idempotent_marker="target.type == 'bigquery'",
    # Generous headroom, not a tight fit: another rule may wrap this
    # `target.type == 'bigquery'` ternary inside further Jinja (e.g. a macro
    # call argument), pushing the marker further from the match than a
    # narrow lookbehind would catch — a false miss here re-flags an
    # already-fixed occurrence as new and re-applies the rewrite, nesting
    # ternaries on a second `fix` run instead of converging.
    lookbehind=150,
)

MANUAL_FUNCTION_RULE = RegexRule(
    pattern=re.compile(
        # Negative lookbehind excludes calls already dispatched through the dbt
        # cross-database namespace (e.g. `dbt.current_timestamp()`) — without it, a
        # name that's both a BigQuery builtin and a dbt macro (CURRENT_TIMESTAMP)
        # self-matches its own fixed output, since the macro call literally contains
        # the same function-name substring.
        r"(?<!dbt\.)\b(?P<name>" + "|".join(BIGQUERY_MACRO_AVAILABLE_NO_AUTOFIX) + r")\s*\(",
        re.IGNORECASE,
    ),
    kind=lambda m: f"{m.group('name').upper()}(...)",
    describe=lambda m: BIGQUERY_MACRO_AVAILABLE_NO_AUTOFIX[m.group("name").upper()],
    support=SUPPORT_MANUAL,
    fixable=False,
)

BARE_CURRENT_DATE_RULE = RegexRule(
    # Bare CURRENT_DATE() call, not already wrapped in a cross-database macro. The
    # surrounding-quote lookaround excludes occurrences inside an already-fixed
    # `dbt.dateadd(..., 'current_date()')`/`dbt.datediff(...)` call, where
    # `current_date()` is preserved verbatim as a quoted Jinja string argument (not
    # live SQL) by DATEADD_RULE/DATEDIFF_RULE. No native `dbt.current_date()` macro
    # exists (checked the cross-database macros reference — only
    # `dbt.current_timestamp()` does), so the fix casts a timestamp to date instead;
    # `dbt.cast` (not `safe_cast`) since that cast cannot fail.
    pattern=re.compile(r"(?<!')\bcurrent_date\s*\(\s*\)(?!')", re.IGNORECASE),
    kind="CURRENT_DATE()",
    describe=lambda m: "dbt.cast(dbt.current_timestamp(), api.Column.translate_type('date'))",
)

CONCAT_RULE = ConcatRule()


def _exclude_date_timestamp(bq_types: dict[str, str]) -> dict[str, str]:
    """`date`/`timestamp` are excluded from contract/seed type rewrites: same
    literal valid on both BigQuery and every target dialect probed so far —
    nothing to fix."""
    return {bq: probed for bq, probed in bq_types.items() if bq not in ("date", "timestamp")}


def build_contract_data_type_rule(
    bq_types: dict[str, str], target_types: dict[str, str], target_dialect: str, hybrid: bool
) -> Rule:
    """`data_type:` contract literals."""
    contract_types = _exclude_date_timestamp(bq_types)
    contract_targets = {bq: target_types[bq] for bq in contract_types}

    def _ternary(m: re.Match) -> str:
        bq_type = m.group("type").lower()
        return _target_ternary(contract_targets[bq_type], contract_types[bq_type], target_dialect, hybrid)

    return RegexRule(
        pattern=re.compile(
            r"^(?P<indent>[ \t]*)data_type:[ \t]*(?P<type>" + "|".join(contract_types) + r")[ \t]*$",
            re.IGNORECASE | re.MULTILINE,
        ),
        kind=lambda m: f"data_type: {m.group('type').lower()}",
        describe=_ternary,
        replacement=lambda m: f"{m.group('indent')}data_type: {_ternary(m)}",
        support=SUPPORT_TARGET_TERNARY,
    )


def build_seed_column_type_rule(
    bq_types: dict[str, str], target_types: dict[str, str], target_dialect: str, hybrid: bool
) -> Rule:
    """dbt seed `config.column_types.<col>: <type>` has the same portability trap as
    contract `data_type:`, but the literal can appear in *either* direction —
    BigQuery's probed literal if written for the dev/prod target, or the target
    dialect's probed literal if written against `--target`. Every key normalizes to
    the same (bigquery_literal, target_literal) pair regardless of which was written.
    """
    seed_types = _exclude_date_timestamp(bq_types)
    pattern_map: dict[str, tuple[str, str]] = {}
    for bq_type in seed_types:
        bq_literal, target_literal = seed_types[bq_type], target_types[bq_type]
        # Same literal on both dialects (e.g. int64 -> "bigint" everywhere,
        # per type_map.json) needs no ternary — a plain literal is already
        # portable. Skipping it here also avoids flagging
        # build_seed_missing_column_types_rules' own plain-literal output as
        # a further "fix" (it would just wrap it in a no-op `'bigint' if ...
        # else 'bigint'` ternary).
        if bq_literal == target_literal:
            continue
        pattern_map[bq_literal.lower()] = (bq_literal, target_literal)
        pattern_map[target_literal.lower()] = (bq_literal, target_literal)

    def _ternary(m: re.Match) -> str:
        bq_literal, target_literal = pattern_map[m.group("type").lower()]
        return _target_ternary(target_literal, bq_literal, target_dialect, hybrid)

    return RegexRule(
        pattern=re.compile(
            r"^(?P<indent>[ \t]*)(?P<col>\w+):[ \t]*(?P<type>"
            + "|".join(re.escape(k) for k in pattern_map)
            + r")[ \t]*$",
            re.IGNORECASE | re.MULTILINE,
        ),
        kind=lambda m: f"column_types.{m.group('col')}: {m.group('type').lower()}",
        describe=_ternary,
        replacement=lambda m: f"{m.group('indent')}{m.group('col')}: {_ternary(m)}",
        support=SUPPORT_TARGET_TERNARY,
    )


# `seed_scraping__stations_brands`/`_recovered` have no `column_types` config at
# all, so DuckDB's CSV type inference picks INTEGER for `station_id` (fits the
# sampled values) while `int_scraping__station_brands_prep.yml`'s enforced
# contract declares BIGINT (INT64's cross-database mapping) — a contract
# failure on `target=duckdb` only. `build_seed_column_type_rule` above only
# *rewrites* an existing (already BigQuery- or target-literal) column_types
# entry; there is nothing to rewrite here, the config block itself is
# missing, so this inserts it fresh.
#
# NOT probed via type_map.json/CAST_TYPE_CANDIDATES like the rest of this
# module: those probe what a `cast(1 as {{ dbt.type_bigint() }})` *expression*
# compiles to (both render "bigint" — a CAST-context synonym BigQuery
# accepts). Seed `column_types` is a different context: dbt's seed materialization
# uses the literal directly as a raw catalog DDL column type, not through a
# cast. Verified by running `dbt seed --target dev` with `column_types:
# {station_id: bigint}`: BigQuery rejected it ("Invalid value for type: BIGINT
# is not a valid value") — its `CREATE TABLE` DDL requires the literal
# `INT64`, unlike a `CAST(... AS BIGINT)` expression. So this needs a real
# per-adapter ternary, using each adapter's actual DDL type keyword.
SEED_DDL_TYPE_LITERALS: dict[str, dict[str, str]] = {
    "int64": {"bigquery": "int64", "duckdb": "bigint"},
}

SEED_MISSING_COLUMN_TYPES: dict[str, dict[str, str]] = {
    "seed_scraping__stations_brands": {"station_id": "int64"},
    "seed_scraping__stations_brands_recovered": {"station_id": "int64"},
}


def build_seed_missing_column_types_rules(
    bq_types: dict[str, str], target_types: dict[str, str], target_dialect: str, hybrid: bool
) -> list[Rule]:
    rules: list[Rule] = []
    for seed_name, columns in SEED_MISSING_COLUMN_TYPES.items():
        # (col, rendered ternary) pairs, computed once — kept apart from the
        # per-match indent so no further string-templating touches the
        # ternary's own literal `{{`/`}}` (a second `.format()`/f-string pass
        # over already-rendered `{{ ... }}` text would collapse it to `{ }`).
        col_ternaries = [
            (
                col,
                _target_ternary(
                    SEED_DDL_TYPE_LITERALS[abstract_type][target_dialect],
                    SEED_DDL_TYPE_LITERALS[abstract_type]["bigquery"],
                    target_dialect,
                    hybrid,
                ),
            )
            for col, abstract_type in columns.items()
        ]

        def _replacement(m: re.Match, _cols: list[tuple[str, str]] = col_ternaries) -> str:
            indent = m.group("indent")
            body = "\n".join(f"{indent}      {col}: {ternary}" for col, ternary in _cols)
            return f"{m.group(0)}{indent}  config:\n{indent}    column_types:\n{body}\n"

        def _describe(m: re.Match, _cols: list[tuple[str, str]] = col_ternaries) -> str:
            return ", ".join(f"{col}: {t}" for col, t in _cols)

        rules.append(
            RegexRule(
                pattern=re.compile(
                    r"^(?P<indent>[ \t]*)- name: " + re.escape(seed_name) + r"$\n(?![ \t]*config:)",
                    re.MULTILINE,
                ),
                kind=f"{seed_name}: missing config.column_types",
                describe=_describe,
                replacement=_replacement,
                support=SUPPORT_TARGET_TERNARY,
            )
        )
    return rules


SOURCE_DATABASE_RULE = RegexRule(
    # `sources: - name: ... database: <bigquery_project_id>` — a source-level
    # `database:` hardcoded to the BigQuery project id makes `source(...)`
    # resolve to a catalog that doesn't exist on any other adapter (confirmed:
    # `dbt run --target duckdb` on a model selecting this source raised
    # `Binder Error: Catalog "my-project" does not exist!`). No probing
    # needed — `target.database` is standard dbt Jinja context on every adapter
    # (resolves to the target's own configured database/catalog, e.g. the
    # DuckDB file's catalog name), so this is a static ternary like
    # SUPPORT_TARGET_TERNARY's contract data_type rewrite, not a probed literal.
    # Static, so the pattern is scoped to a bare identifier value (letters,
    # digits, underscore, hyphen — a valid BigQuery project id shape) with
    # nothing else on the line, so it can't accidentally match an
    # already-rewritten `database: "{{ ... }}"` line (starts with `"`, not an
    # identifier char) — naturally idempotent, no idempotent_marker needed.
    pattern=re.compile(r"^(?P<indent>[ \t]*)database:[ \t]*(?P<db>[A-Za-z_][\w-]*)[ \t]*$", re.MULTILINE),
    kind=lambda m: f"database: {m.group('db')}",
    describe=lambda m: f"target.type == 'bigquery' ternary (keeps '{m.group('db')}' on BigQuery, target.database elsewhere)",
    replacement=lambda m: (
        f"{m.group('indent')}database: \"{{{{ '{m.group('db')}' if target.type == 'bigquery' else target.database }}}}\""
    ),
    support=SUPPORT_TARGET_TERNARY,
)


INCREMENTAL_PREDICATES_RULE = RegexRule(
    # `config.incremental_predicates` is a list of raw SQL predicate strings
    # spliced verbatim into the MERGE statement — like contract `data_type`/seed
    # `column_types`, properties.yml can't use the dbt.* macro namespace here (no
    # model-compilation Jinja context, just plain yml rendering: confirmed by
    # `dbt run --target duckdb` raising "Compilation Error ... 'dbt' is
    # undefined" when a dbt.dateadd(...) call was tried in this position), so a
    # BigQuery-only date function (DATE_SUB/DATE_ADD/DATE_DIFF/...) has no
    # macro-only fix. The only proven-working escape hatch (already shipped in
    # agg_daily_fuel) is a `target.type == 'duckdb'` ternary that disables the
    # predicate entirely on DuckDB — merge runs unfiltered there instead, which
    # is fine for a single-file local target with no partition pruning to lose.
    pattern=re.compile(
        r"^(?P<indent>[ \t]*)incremental_predicates:[ \t]*"
        r"(?P<list>\[[^\n\]]*(?:date_(?:add|sub)|date_diff|datetime_diff|timestamp_diff)\([^\n\]]*\])"
        r"[ \t]*$",
        re.MULTILINE | re.IGNORECASE,
    ),
    kind="incremental_predicates (unguarded BigQuery-only function)",
    describe=lambda m: f"none if target.type == 'duckdb' else {m.group('list')}",
    replacement=lambda m: (
        f"{m.group('indent')}incremental_predicates: \"{{{{ none if target.type == 'duckdb' else "
        f"{m.group('list').replace(chr(34), chr(92) + chr(34))} }}}}\""
    ),
    support=SUPPORT_TARGET_TERNARY,
)


# `data_gouv.fuel_prices`/`fuel_prices_historic` are BigQuery-only external
# tables (no DuckDB-side table exists) — `dbt run --target duckdb` on any
# model selecting these fails with "Table with name ... does not exist!".
# `feat/duckdb-scaleway-local` already solved this once: dbt-duckdb's
# `config.external_location` lets a source resolve to an ad-hoc
# `read_parquet(...)` call instead of a catalog table, reading the same
# production data mirrored to Scaleway S3 (the `scw_fr_par` secret already
# configured in profiles.yml's `duckdb`/`local` targets). That branch's
# source file predates this one's structure, so only the `external_location`
# values are ported forward, anchored on each table's (verified unique in
# this repo) `error_after:` freshness line. `target.type == 'bigquery'`
# resolution (the source's `database:` config) is untouched — this only adds
# a DuckDB-only escape hatch, not a rewrite.
SOURCE_EXTERNAL_LOCATION_MAP: dict[str, str] = {
    r"error_after:[ \t]*\{count: 49, period: hour\}": (
        "read_parquet('s3://my-bucket/landing/prices/year=*/month=*/day=*/data.parquet', hive_partitioning=true)"
    ),
    r"error_after:[ \t]*\{count: 120, period: day\}": (
        "read_parquet('s3://my-bucket/landing/historic/prices.parquet')"
    ),
}


def build_source_external_location_rules() -> list[Rule]:
    rules: list[Rule] = []
    for anchor_pattern, read_parquet_expr in SOURCE_EXTERNAL_LOCATION_MAP.items():
        ternary = f"\"{{{{ \\\"{read_parquet_expr}\\\" if target.type == 'duckdb' else none }}}}\""

        def _replacement(m: re.Match, _ternary: str = ternary) -> str:
            # `error_after:` is a child of `freshness:`, one level deeper than
            # `external_location:` needs to be (a sibling of `freshness:`/
            # `loaded_at_field:` under `config:`) — drop one indent level
            # (2 spaces, this file's consistent indent unit) from the anchor.
            # Nested under `meta:`, not a direct `config:` key: dbt-core
            # flags any non-standard key placed straight under `config:` as
            # deprecated (`CustomKeyInConfigDeprecation`). dbt-duckdb reads
            # `external_location` from the same merged dict either way
            # (`SourceConfig.create_from_source` merges `source.meta` and
            # `source.config.extra`), so nesting under `meta:` is a pure
            # deprecation-silencing move with no behavior change — verified
            # by reading dbt-duckdb's own source (`utils.py`/`relation.py`),
            # not assumed.
            parent_indent = m.group("indent")[:-2]
            return f"{m.group(0)}{parent_indent}meta:\n{parent_indent}  external_location: {_ternary}\n"

        def _describe(m: re.Match, _t: str = ternary) -> str:
            return f"meta.external_location: {_t}"

        rules.append(
            RegexRule(
                pattern=re.compile(
                    r"^(?P<indent>[ \t]*)" + anchor_pattern + r"[ \t]*\n(?![ \t]*(?:external_location:|meta:))",
                    re.MULTILINE,
                ),
                kind="missing config.external_location",
                describe=_describe,
                replacement=_replacement,
                support=SUPPORT_TARGET_TERNARY,
            )
        )
    return rules


def build_sql_rules() -> list[Rule]:
    """No probed types needed here anymore: every remaining SQL-side rule either
    has a single trustworthy macro (build_cast_rule) or is a static pattern —
    only contract/seed YAML rewrites still need probed literals (properties.yml
    can't use the dbt.* macro namespace at all, so there's no macro-only fix
    available there the way there is for raw .sql)."""
    return [
        # Runs first: turns backtick-quoted identifiers into `{{ adapter.quote(...) }}`
        # blocks, so the cast rule below sees a `{{ ... }}` expr it correctly unwraps
        # instead of a raw backtick token it would otherwise wrap in quotes verbatim.
        BACKTICK_IDENTIFIER_RULE,
        build_cast_rule(),
        STRAY_TYPE_FLOAT_RULE,
        DECIMAL_PRECISION_RULE,
        DECIMAL_DIVISION_RULE,
        BIGNUMERIC_MANUAL_RULE,
        DOUBLE_QUOTED_LITERAL_RULE,
        DATEDIFF_RULE,
        DATEADD_RULE,
        REGEXP_CONTAINS_RULE,
        APPROX_QUANTILES_OFFSET_RULE,
        STALE_APPROX_QUANTILE_MEDIAN_RULE,
        INITCAP_RULE,
        MANUAL_FUNCTION_RULE,
        # Runs after DATEDIFF_RULE/DATEADD_RULE: those already consume and rewrite any
        # current_date() nested inside date_sub/date_add/date_diff calls (preserved
        # verbatim as a quoted Jinja string argument in their output, which
        # BARE_CURRENT_DATE_RULE's surrounding-quote lookaround skips regardless).
        BARE_CURRENT_DATE_RULE,
        CONCAT_RULE,
    ]
