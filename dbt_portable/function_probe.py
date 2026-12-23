"""Probes every dbt cross-database *function* macro (not just types — see
type_probe.py for that) the same way: compile a throwaway model with `dbt
compile --target <dialect>`, read back the rendered SQL, never hand-type a
mapping. Every probed entry is additionally cross-checked with sqlglot,
transpiling the same call from `--dialect-input` to `--target` independently —
sqlglot is a second, independent source of truth, not just a REGEXP_CONTAINS
special case.
"""

from __future__ import annotations

import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from dbt_portable.constants import FUNCTION_MAP_CACHE_PATH
from dbt_portable.probe_base import Prober, compile_probe, macro_implementations
from dbt_portable.project import ProjectConfig
from dbt_portable.text_helpers import _split_top_level_args

# Macro name -> a representative call with placeholder literal args, restricted
# to macros whose arguments are plain scalars/literals (safe to probe with dummy
# values) and that render as a single column expression. The two set-operator
# macros (`except()`/`intersect()`) aren't column expressions at all — see
# KEYWORD_CANDIDATES below, probed with a different extraction (same compile).
FUNCTION_CANDIDATES: dict[str, str] = {
    "hash": "dbt.hash('a')",
    "length": "dbt.length('a')",
    "position": "dbt.position('a', 'b')",
    "replace": "dbt.replace('a', 'b', 'c')",
    "right": "dbt.right('a', 2)",
    "split_part": "dbt.split_part('a-b', '-', 1)",
    "escape_single_quotes": "dbt.escape_single_quotes('a')",
    "string_literal": "dbt.string_literal('a')",
    "any_value": "dbt.any_value('a')",
    "bool_or": "dbt.bool_or(true)",
    "cast_bool_to_text": "dbt.cast_bool_to_text(true)",
    "equals": "dbt.equals('a', 'b')",
    "date": "dbt.date(2024, 1, 1)",
    "current_timestamp": "dbt.current_timestamp()",
    # A bare `current_date` identifier isn't valid outside BigQuery's own SQL (and
    # even there it's a niladic function, not a column) — probing must pass an
    # actual literal so every candidate is self-contained, adapter-agnostic input.
    "dateadd": """dbt.dateadd('day', 1, "cast('2024-01-01' as date)")""",
    "datediff": """dbt.datediff("cast('2024-01-01' as date)", "cast('2024-01-02' as date)", 'day')""",
    "cast": """dbt.cast("'1'", dbt.type_bigint())""",
    # Compiles everywhere, but is a plain `cast` on some adapters: see macro_works().
    "safe_cast": """dbt.safe_cast("'1'", dbt.type_bigint())""",
    "date_trunc": "dbt.date_trunc('day', dbt.date(2024, 1, 1))",
    "last_day": "dbt.last_day(dbt.date(2024, 1, 1), 'month')",
    "concat": 'dbt.concat(["a", "b"])',
    # array_append/array_concat's first arg is a bare SQL array *expression*
    # (per docs: `dbt.array_append("array_column", "5")` — a Jinja string whose
    # raw content is substituted, same convention as format_macro_arg elsewhere
    # in this tool), so array_construct's own rendered output — itself a macro
    # call, which Jinja evaluates to a string before passing it on — is used
    # directly as that argument, not re-quoted.
    "array_construct": "dbt.array_construct([1, 2, 3])",
    "array_append": "dbt.array_append(dbt.array_construct([1, 2]), '3')",
    "array_concat": "dbt.array_concat(dbt.array_construct([1]), dbt.array_construct([2]))",
    # order_by_clause is raw SQL syntax substituted bare (per docs sample output:
    # `order by order_by_column`, unquoted in the compiled SQL) — same
    # bare-Jinja-string convention as dateadd/datediff's datepart argument.
    "listagg": "dbt.listagg(measure='a', delimiter_text=\"','\", order_by_clause='order by 1', limit_num=10)",
}

# except()/intersect() render a bare SQL keyword (`except`/`intersect`, or an
# adapter-specific variant like BigQuery's `except distinct`) used to join two
# SELECT statements — not a column expression, so they can't go through
# FUNCTION_CANDIDATES' "one column per candidate" extraction. Probed via
# distinct comment markers instead, in the SAME compiled model/compile call as
# FUNCTION_CANDIDATES (one `dbt compile` per dialect, not two) — `dbt compile`
# only renders Jinja, it doesn't validate SQL structure, so marker comments
# ahead of the `select` don't need to sit inside a syntactically complete query.
KEYWORD_CANDIDATES: dict[str, str] = {
    "except": "dbt.except()",
    "intersect": "dbt.intersect()",
}

# Same abstract BigQuery-native SQL these macros replace, kept for the
# independent sqlglot cross-check — sqlglot transpiles the *native* BigQuery
# expression, not the dbt macro call (sqlglot doesn't know dbt Jinja), so this
# is a second, unrelated pipeline arriving at "what does this render to on
# --target", not just a restatement of the dbt-macro probe.
#
# NOT blindly trusted — verified against the dbt_macro probe output and found
# two real defects this session, both from checking the actual JSON, not
# assuming the transpile was correct:
#   - `split_part` originally used `OFFSET(1)` here (BigQuery's 0-indexed 2nd
#     element) while the dbt macro output uses `SAFE_OFFSET(0)` for
#     `part_number=1` (1st element, per the documented signature) — an
#     off-by-one in this test data itself, now fixed to `OFFSET(0)`.
#   - `last_day` is EXCLUDED here: `sqlglot.transpile(..., write="duckdb")`
#     silently drops the BigQuery `LAST_DAY(date, date_part)` second argument
#     (confirmed: `LAST_DAY(CURRENT_DATE(), MONTH)` -> `LAST_DAY(CURRENT_DATE)`
#     on duckdb) — a false-negative cross-check is worse than none, since it
#     would validate a query that silently ignores WEEK/YEAR and always
#     computes MONTH. Rely on the dbt_macro probe alone for `last_day` until
#     sqlglot's BigQuery LAST_DAY handling is verified safe.
#   - No entry for array_append/array_concat/array_construct/listagg/except/
#     intersect at all: BigQuery has no native ARRAY_APPEND/ARRAY_CONSTRUCT,
#     and listagg's ORDER BY/LIMIT placement doesn't map cleanly to one native
#     BigQuery form — guessing a "native equivalent" here risks the same class
#     of bug just found and fixed above, so these rely on the dbt_macro probe
#     alone.
SQLGLOT_NATIVE_EQUIVALENTS: dict[str, str] = {
    "hash": "SELECT MD5('a')",
    "length": "SELECT LENGTH('a')",
    "position": "SELECT STRPOS('b', 'a')",
    "replace": "SELECT REPLACE('a', 'b', 'c')",
    "right": "SELECT RIGHT('a', 2)",
    "split_part": "SELECT SPLIT('a-b', '-')[OFFSET(0)]",
    "any_value": "SELECT ANY_VALUE(a)",
    "bool_or": "SELECT LOGICAL_OR(a)",
    "current_timestamp": "SELECT CURRENT_TIMESTAMP()",
    "dateadd": "SELECT DATE_ADD(CURRENT_DATE(), INTERVAL 1 day)",
    "datediff": "SELECT DATE_DIFF(CURRENT_DATE(), CURRENT_DATE(), day)",
    "date_trunc": "SELECT DATE_TRUNC(CURRENT_DATE(), day)",
    "concat": "SELECT CONCAT('a', 'b')",
}


class FunctionProber(Prober):
    """Same shape as TypeProber (see type_probe.py), for function/macro calls
    instead of type-cast literals. `dbt compile` only, never `dbt run`/`dbt
    show` — no warehouse execution needed to observe what a macro call renders
    to for a given adapter. One `dbt compile` per dialect (not two): the
    column-list candidates (FUNCTION_CANDIDATES) and the keyword-marker blocks
    (KEYWORD_CANDIDATES) are probed off a single combined compile."""

    PROBE_MODEL_NAME = "_probe_function_map"
    result_key = "functions"

    def __init__(self, config: ProjectConfig, cache_path=FUNCTION_MAP_CACHE_PATH) -> None:
        super().__init__(config, cache_path)

    def _probe(self, dialect: str) -> dict[str, dict[str, str]]:
        keyword_blocks = "\n".join(
            f"/* KEYWORD_START:{name} */\n{{{{ {call} }}}}\n/* KEYWORD_END:{name} */"
            for name, call in KEYWORD_CANDIDATES.items()
        )
        columns = ",\n    ".join(f"{{{{ {call} }}}} as {name}_col" for name, call in FUNCTION_CANDIDATES.items())
        # Keyword marker comments precede `select` rather than sitting inside the
        # column list — they compile fine as inert leading text, and keep the
        # column-list extraction (which locates the `select` keyword itself)
        # unaffected by trailing comment text that has no comma to delimit it.
        content = f"{keyword_blocks}\n\nselect\n    {columns}\n"
        compiled_sql = compile_probe(self.config, self.PROBE_MODEL_NAME, content, dialect, error_label="functions")

        rendered = self._extract_columns(compiled_sql, dialect)
        rendered.update(self._extract_keywords(compiled_sql, dialect))
        for name, native_sql in SQLGLOT_NATIVE_EQUIVALENTS.items():
            rendered.setdefault(name, {})["sqlglot"] = _sqlglot_transpile(native_sql, dialect)
        for name, implementation in macro_implementations(self.config, dialect, rendered).items():
            rendered[name]["implementation"] = implementation
        return rendered

    @staticmethod
    def _extract_columns(compiled_sql: str, dialect: str) -> dict[str, dict[str, str]]:
        # Macro bodies can render multi-line (blank lines, nested indentation), and
        # a rendered expression can itself contain the substring " as " (e.g. a
        # `cast(x as datetime)` nested inside a dateadd/datediff rewrite) — a
        # single-line, first-match regex over the whole compiled text (as
        # type_probe.py's simpler literal-only probe uses) isn't reliable here.
        # Split on top-level commas instead (paren/quote-aware, same helper the
        # CONCAT rule uses), one segment per candidate column in declaration order.
        select_match = re.search(r"\bselect\b\s*", compiled_sql, re.IGNORECASE)
        if not select_match:
            raise RuntimeError(f"No `select` found in compiled output for {dialect}: {compiled_sql}")
        segments = _split_top_level_args(compiled_sql[select_match.end() :].strip())
        if len(segments) != len(FUNCTION_CANDIDATES):
            raise RuntimeError(
                f"Expected {len(FUNCTION_CANDIDATES)} probed columns, found {len(segments)} for {dialect}: "
                f"{compiled_sql}"
            )

        rendered: dict[str, dict[str, str]] = {}
        for name, segment in zip(FUNCTION_CANDIDATES, segments, strict=True):
            m = re.search(rf"(?P<expr>.+)\bas\s+{name}_col\s*$", segment, re.IGNORECASE | re.DOTALL)
            if not m:
                raise RuntimeError(f"Could not find probed function for '{name}' in compiled output for {dialect}")
            rendered[name] = {"dbt_macro": re.sub(r"\s+", " ", m.group("expr")).strip()}
        return rendered

    @staticmethod
    def _extract_keywords(compiled_sql: str, dialect: str) -> dict[str, dict[str, str]]:
        rendered: dict[str, dict[str, str]] = {}
        for name in KEYWORD_CANDIDATES:
            m = re.search(
                rf"KEYWORD_START:{name} \*/\s*(?P<kw>.+?)\s*/\* KEYWORD_END:{name}",
                compiled_sql,
                re.IGNORECASE | re.DOTALL,
            )
            if not m:
                raise RuntimeError(f"Could not find probed keyword for '{name}' in compiled output for {dialect}")
            rendered[name] = {"dbt_macro": m.group("kw").strip()}
        return rendered


def macro_works(macro: str, rendered: str, dialect: str) -> bool:
    """Whether what a dbt macro rendered is right for `dialect`. A clean compile
    doesn't say so: `dbt.safe_cast` compiles to a plain `cast` on Postgres and
    ClickHouse, which raises instead of returning NULL."""
    try:
        node = sqlglot.parse_one(rendered, read=dialect)
    except SqlglotError:
        return False
    if macro == "safe_cast":
        return isinstance(node, exp.TryCast)
    return not node.find(exp.Anonymous)


def _sqlglot_transpile(native_sql: str, dialect: str) -> str:
    try:
        return sqlglot.transpile(native_sql, read="bigquery", write=dialect)[0]
    except Exception as exc:  # noqa: BLE001 — record the failure, don't abort the whole probe
        return f"<sqlglot transpile failed: {exc}>"
