from __future__ import annotations

import pytest

from dbt_portable.text_helpers import (
    _find_matching_paren,
    _split_top_level_args,
    find_concat_calls,
    format_concat_arg,
    format_macro_arg,
    transpile_to_duckdb,
)


def test_format_macro_arg_plain_identifier():
    assert format_macro_arg("some_column") == "'some_column'"


def test_format_macro_arg_unwraps_jinja_expression():
    assert format_macro_arg("{{ postal_code_column }}") == "postal_code_column"


def test_format_concat_arg_plain_literal_is_quoted():
    assert format_concat_arg("year_column") == '"year_column"'


def test_format_concat_arg_escapes_double_quotes():
    assert format_concat_arg('a"b') == '"a\\"b"'


def test_format_concat_arg_unwraps_jinja_expression():
    assert format_concat_arg("{{ address_column }}") == "address_column"


def test_find_matching_paren():
    text = "foo(bar(1, 2), 3)"
    assert _find_matching_paren(text, 3) == len(text) - 1


def test_find_matching_paren_unbalanced_raises():
    with pytest.raises(ValueError, match="Unbalanced parentheses"):
        _find_matching_paren("foo(bar", 3)


def test_split_top_level_args_simple():
    assert _split_top_level_args("a, b, c") == ["a", "b", "c"]


def test_split_top_level_args_respects_nesting_and_quotes():
    assert _split_top_level_args("f(a, b), 'x, y', c") == ["f(a, b)", "'x, y'", "c"]


def test_find_concat_calls_basic():
    calls = find_concat_calls("select CONCAT(a, b) as c")
    assert len(calls) == 1
    start, end, args = calls[0]
    assert args == ["a", "b"]
    assert "CONCAT(a, b)" in "select CONCAT(a, b) as c"[start:end]


def test_find_concat_calls_skips_already_fixed_dbt_concat():
    assert find_concat_calls("select {{ dbt.concat(['a', 'b']) }} as c") == []


def test_transpile_to_duckdb_masks_jinja_blocks():
    result = transpile_to_duckdb("INITCAP({{ some_col }})")
    assert "{{ some_col }}" in result
