from __future__ import annotations

from dbt_portable.text_helpers import _split_top_level_args


def test_split_ignores_nested_and_quoted_commas():
    assert _split_top_level_args("a, f(b, c), 'd, e', [1, 2]") == ["a", "f(b, c)", "'d, e'", "[1, 2]"]


def test_split_handles_escaped_quotes():
    assert _split_top_level_args(r"'it\'s, ok', b") == [r"'it\'s, ok'", "b"]
