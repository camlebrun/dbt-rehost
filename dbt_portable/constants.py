"""Shared constants: paths, support-level labels, and the dbt cross-database
macro reference (https://docs.getdbt.com/reference/dbt-jinja-functions/cross-database-macros).
"""

from __future__ import annotations

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
SCAN_DIRS = ["models", "macros"]
TYPE_MAP_CACHE_PATH = PACKAGE_ROOT / "type_map.json"
FUNCTION_MAP_CACHE_PATH = PACKAGE_ROOT / "function_map.json"

# How a probed mapping was verified. `dbt compile` proves what an adapter renders,
# not that the warehouse accepts it or computes the right value — only real
# execution (`dbt show`/`dbt run`) earns CONFIDENCE_RUN.
CONFIDENCE_COMPILE = "compile-verified"
CONFIDENCE_RUN = "run-verified"

# Per-provider support levels shown in the "Support" column of the CLI table and report.
SUPPORT_NATIVE = "native macro — all adapters, auto-fixed"
SUPPORT_MANUAL = "macro available — manual rewrite (arg order varies by adapter)"
SUPPORT_SQLGLOT_FALLBACK = "no macro — sqlglot fallback (bigquery native, duckdb transpiled), auto-fixed"
SUPPORT_TARGET_TERNARY = (
    "target.type ternary — auto-fixed (dbt.* cross-database macros are not available "
    "when dbt renders properties.yml, verified: 'dbt' is undefined)"
)
SUPPORT_FORMULA_REWRITE = (
    "no macro, no reliable sqlglot transpile — mechanical formula rewrite "
    "(target.type ternary), auto-fixed"
)

# Abstract type name -> dbt cross-database macro/literal to probe, per
# https://docs.getdbt.com/reference/dbt-jinja-functions/cross-database-macros. These
# macro *names* are the stable, documented dbt API. What's unsafe to hardcode is
# what each one *renders to* on a given adapter: the docs give no adapter-specific
# precision guarantee for type_float()/type_numeric() (confirmed: dbt.type_float()
# renders to DuckDB's single-precision FLOAT, not the DOUBLE a contract may need).
# So neither side of a BigQuery<->target mapping is ever assumed — TypeProber
# compiles this candidate list with dbt Core against BOTH dialects (one `dbt
# compile` run per dialect) and reads back what each one actually rendered to. See
# openspec/changes/duckdb-contract-type-portability/adr-type-mapping-strategy.md.
# Every abstract type maps to exactly one documented dbt.type_*() macro, on
# purpose — no per-dialect override table. This tool must generalize to any
# dialect pair dbt supports, not just bigquery/duckdb, so it can't hardcode
# "which macro name is right for adapter X" without reintroducing the same
# unverified-guess failure mode this whole mechanism exists to eliminate. If a
# given macro renders a literal that's wrong for some dialect (e.g. a width
# mismatch), probing still surfaces the *actual* rendered value — `analyze`
# reports it like any other finding, and a human decides, the same fallback
# already used here for any pattern that can't be safely auto-rewritten (see
# SUPPORT_MANUAL below).
CAST_TYPE_CANDIDATES = {
    # NOT dbt.type_string(): verified via `dbt compile` (both bigquery and duckdb)
    # that `api.Column.translate_type('string')` renders byte-for-byte identical
    # output (`string` on bigquery, `TEXT` on duckdb) to `dbt.type_string()`. Using
    # `translate_type` keeps every CAST_TYPE_CANDIDATES entry on the same
    # `api.Column.translate_type` mechanism as `date`, rather than mixing in the
    # separate `dbt.type_*()` macro family for no behavioral gain.
    "string": "api.Column.translate_type('string')",
    # NOT dbt.type_float(): measured (docs/cross_database_portability_learnings.md,
    # "dbt.type_float() vs dbt.type_numeric()") that it silently loses precision
    # on DuckDB (4-byte FLOAT) vs. BigQuery (8-byte FLOAT64). Also NOT
    # dbt.type_numeric() (default__type_numeric() = NUMERIC(28,6) via the
    # type_numeric() *macro*, which hardcodes that scale rather than deferring
    # to each adapter's native default). Also NOT `api.Column.translate_type
    # ('numeric')`: it renders the bare keyword `NUMERIC`, which is fine as SQL
    # but produces a pointless self-identical `'numeric' if target.type == ...
    # else 'numeric'` ternary in contract/seed YAML with no actual portability
    # signal. `DECIMAL` is a documented synonym of `NUMERIC` on both BigQuery
    # and DuckDB (see DECIMAL_PRECISION_RULE in rules.py — sqlglot confirms both
    # transpile identically), so it's used as a plain literal (not a macro call,
    # nothing to probe) everywhere float64 appears — casts, contract data_type,
    # and seed column_types alike.
    "float64": "'decimal'",
    "int64": "dbt.type_bigint()",
    "date": "api.Column.translate_type('date')",
    "timestamp": "dbt.type_timestamp()",
    "numeric": "dbt.type_numeric()",
    "bool": "dbt.type_boolean()",
}

# Complete reference of the 34 dbt cross-database macros, used to print an
# appendix in the analyze report even for macros this repo doesn't currently need.
MACRO_REFERENCE: dict[str, str] = {
    "type_bigint()": "Database-specific BIGINT type",
    "type_boolean()": "Database-specific BOOLEAN type",
    "type_float()": "Database-specific FLOAT type",
    "type_int()": "Database-specific INT type",
    "type_numeric()": "Database-specific NUMERIC type",
    "type_string()": "Database-specific TEXT type",
    "type_timestamp()": "Database-specific TIMESTAMP type",
    "current_timestamp()": "Current date and time for the system",
    "except()": "ANSI SQL-92 set difference operator",
    "intersect()": "ANSI SQL-92 set intersection operator",
    "array_append(array, new_element)": "Appends an element to the end of an array",
    "array_concat(array_1, array_2)": "Concatenation of two arrays",
    "array_construct(inputs, data_type)": "Constructs an array from a set of inputs",
    "concat(fields)": "Combines a list of strings together",
    "hash(field)": "Hash (MD5) of an expression cast as string",
    "length(expression)": "Number of characters in a string",
    "position(substring_text, string_text)": "1-based position of substring",
    "replace(field, old_chars, new_chars)": "Replaces all occurrences of a substring",
    "right(string_text, length_expression)": "N rightmost characters from a string",
    "split_part(string_text, delimiter_text, part_number)": "Splits string by delimiter, returns part number",
    "escape_single_quotes(value)": "Escapes single quotes in string literals",
    "string_literal(value)": "Converts a Jinja string into a SQL string literal",
    "any_value(expression)": "Some non-deterministic value from the group",
    "bool_or(expression)": "Logical OR of all non-NULL expressions",
    "listagg(measure, delimiter_text, order_by_clause, limit_num)": "Concatenated group values separated by a delimiter",
    "cast(field, type)": "Casts a value to a type, raises on failure",
    "cast_bool_to_text(field)": "Casts a boolean value to string",
    "safe_cast(field, type)": "Casts a value, returns NULL on failure",
    "equals(a, b)": "Compares two expressions for equality",
    "date(year, month, day)": "Converts year/month/day into a SQL DATE",
    "dateadd(datepart, interval, from_date_or_timestamp)": "Adds a (possibly negative) interval to a date/timestamp",
    "datediff(first_date, second_date, datepart)": "Difference between two dates (second_date - first_date)",
    "date_trunc(datepart, date)": "Truncates a timestamp to the given datepart",
    "last_day(date, datepart)": "Last day for a given date and datepart",
}

# BigQuery functions that DO have a native dbt cross-database macro, but whose
# argument order/shape is too varied to safely auto-rewrite with a regex (unlike
# cast/date_diff/date_add/date_sub/concat, all of which have a dedicated Rule).
# Detected for the `analyze` report only — `fix` does not rewrite these; a human
# must apply the macro from MACRO_REFERENCE.
BIGQUERY_MACRO_AVAILABLE_NO_AUTOFIX: dict[str, str] = {
    "MD5": "dbt.hash(field)",
    "LENGTH": "dbt.length(expression)",
    "STRPOS": (
        "dbt.position(substring_text, string_text) — note: dbt arg order is "
        "(substring, string), BigQuery STRPOS is (string, substring)"
    ),
    "REPLACE": "dbt.replace(field, old_chars, new_chars)",
    "RIGHT": "dbt.right(string_text, length_expression)",
    "SPLIT": "dbt.split_part(string_text, delimiter_text, part_number)",
    "STRING_AGG": "dbt.listagg(measure, delimiter_text, order_by_clause, limit_num)",
    "LOGICAL_OR": "dbt.bool_or(expression)",
    "ANY_VALUE": "dbt.any_value(expression)",
    "CURRENT_TIMESTAMP": "dbt.current_timestamp()",
    "ARRAY_CONCAT": "dbt.array_concat(array_1, array_2)",
    "DATE_TRUNC": (
        "dbt.date_trunc(datepart, date) — note: dbt arg order is (datepart, date), "
        "BigQuery DATE_TRUNC is (date, datepart)"
    ),
    "LAST_DAY": "dbt.last_day(date, datepart)",
}
