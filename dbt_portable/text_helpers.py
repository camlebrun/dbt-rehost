"""Argument-formatting and paren/quote-aware parsing helpers shared by rules."""

from __future__ import annotations

import re

import sqlglot

# A cast expression that is itself a single Jinja interpolation, e.g.
# `cast({{ postal_code_column }} as string)`. The inner expression must be
# emitted bare (not re-wrapped in `{{ }}` or quoted as a string literal),
# otherwise the rewrite produces invalid nested Jinja delimiters.
JINJA_EXPR_PATTERN = re.compile(r"^\{\{\s*(?P<inner>.+?)\s*\}\}$")


def format_macro_arg(expr: str) -> str:
    """Format a bare SQL expression as a dbt cross-database macro argument.

    Used for `safe_cast`'s `field`, `datediff`/`dateadd`'s date/datepart args: plain
    expressions are passed as a Jinja/Python string (`{{ field }}` in the macro body
    re-emits them bare in the compiled SQL); an expression that's itself a single
    Jinja interpolation is unwrapped instead, to avoid nested `{{ }}` delimiters.
    """
    expr = expr.strip()
    jinja_match = JINJA_EXPR_PATTERN.match(expr)
    if jinja_match:
        return jinja_match.group("inner")
    # Quoting here is Jinja/Python string syntax, not SQL: `{{ field }}` prints a
    # string argument's raw content (unquoted) into the compiled SQL. So
    # `dbt.safe_cast('NULL', ...)` compiles to `safe_cast(NULL as ...)` — the bare
    # SQL keyword — same as any other plain identifier passed this way.
    return f"'{expr}'"


def format_concat_arg(expr: str) -> str:
    """Format one CONCAT(...) argument as an element of `dbt.concat([...])`'s list.

    Per the cross-database macros doc's own examples (`dbt.concat(["column_1",
    "column_2"])`, `dbt.concat(["year_column", "'-'", "month_column", ...])`), a
    bare SQL identifier or literal becomes a double-quoted Jinja string — its
    *content* (the identifier/literal text) is what `dbt.concat` prints verbatim.
    But a `{{ jinja_expr }}` argument (e.g. a macro parameter like
    `{{ address_column }}`) is a *live Jinja variable reference*, not static text —
    quoting it would print the parameter's name instead of the value passed to it
    at call time. So, same rule as `format_macro_arg`: unwrap and leave bare,
    don't re-quote.
    """
    expr = expr.strip()
    jinja_match = JINJA_EXPR_PATTERN.match(expr)
    if jinja_match:
        return jinja_match.group("inner")
    return f'"{expr.replace(chr(34), chr(92) + chr(34))}"'


def _find_matching_paren(text: str, open_paren_idx: int) -> int:
    """Index of the ')' matching the '(' at open_paren_idx, respecting nesting/quotes."""
    depth = 0
    i = open_paren_idx
    in_string: str | None = None
    while i < len(text):
        ch = text[i]
        if in_string:
            if ch == "\\":
                i += 2
                continue
            if ch == in_string:
                in_string = None
        elif ch in ("'", '"'):
            in_string = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError(f"Unbalanced parentheses starting at index {open_paren_idx}")


def _split_top_level_args(arg_text: str) -> list[str]:
    """Split a function-call argument string on top-level commas only."""
    args: list[str] = []
    depth = 0
    in_string: str | None = None
    current: list[str] = []
    i = 0
    while i < len(arg_text):
        ch = arg_text[i]
        if in_string:
            current.append(ch)
            if ch == "\\" and i + 1 < len(arg_text):
                i += 1
                current.append(arg_text[i])
            elif ch == in_string:
                in_string = None
        elif ch in ("'", '"'):
            in_string = ch
            current.append(ch)
        elif ch in "([{":
            depth += 1
            current.append(ch)
        elif ch in ")]}":
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            args.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
        i += 1
    tail = "".join(current).strip()
    if tail:
        args.append(tail)
    return args


def find_concat_calls(text: str) -> list[tuple[int, int, list[str]]]:
    """Every top-level CONCAT(...) call in `text` as (start, end, args) spans."""
    # Negative lookbehind excludes calls already dispatched through the dbt
    # cross-database namespace — without it, `dbt.concat(` self-matches its own
    # fixed output on re-scan, since it literally contains the substring "concat(".
    pattern = re.compile(r"(?<!dbt\.)\bconcat\s*\(", re.IGNORECASE)
    calls = []
    for m in pattern.finditer(text):
        open_idx = m.end() - 1
        try:
            close_idx = _find_matching_paren(text, open_idx)
        except ValueError:
            continue
        args = _split_top_level_args(text[open_idx + 1 : close_idx])
        calls.append((m.start(), close_idx + 1, args))
    return calls


# sqlglot parses raw SQL, not Jinja — a `{{ column_name }}` block is misread as a
# BigQuery STRUCT/JSON literal (curly braces), silently corrupting the transpile. Mask
# each Jinja block with a bare identifier placeholder before handing the expression to
# sqlglot, then restore the original `{{ ... }}` text in the transpiled output.
JINJA_BLOCK_PATTERN = re.compile(r"\{\{.*?\}\}")


def transpile_to_duckdb(expr: str, dialect: str = "duckdb") -> str:
    """Transpile a standalone BigQuery SQL expression to another dialect via sqlglot."""
    placeholders: list[str] = []

    def _stash(m: re.Match) -> str:
        placeholders.append(m.group(0))
        return f"__jinja_{len(placeholders) - 1}__"

    masked = JINJA_BLOCK_PATTERN.sub(_stash, expr)
    prefix = "SELECT "
    wrapped = sqlglot.transpile(prefix + masked, read="bigquery", write=dialect)[0]
    result = wrapped[len(prefix):] if wrapped.startswith(prefix) else wrapped
    for i, placeholder in enumerate(placeholders):
        result = result.replace(f"__jinja_{i}__", placeholder)
    return result
