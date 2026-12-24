from __future__ import annotations

import pytest

from dbt_portable.jinja_mask import MaskedSql, target_guarded_spans


def test_mask_then_restore_is_lossless():
    text = "select {{ a }}, {% if x %} b {% endif %} from t where c = '{{ d }}'"
    masked = MaskedSql(text)
    assert "{" not in masked.text
    assert masked.restore(masked.text) == text


def test_comments_are_hidden_then_restored():
    masked = MaskedSql("a {# cast(x as string) #} b")
    assert "cast" not in masked.text
    assert masked.restore(masked.text) == "a {# cast(x as string) #} b"


def test_offsets_map_back_to_the_original():
    text = "{{ config(\n  x=1\n) }}\n{# note #}\nselect é, foo(a)"
    masked = MaskedSql(text)
    assert masked.original_offset(masked.text.index("foo")) == text.index("foo")


def test_guarded_spans_handle_nesting_and_other_conditions():
    text = "{% if is_incremental() %}a{% if target.type == 'x' %}b{% if y %}c{% endif %}d{% endif %}e{% endif %}"
    ((start, end),) = target_guarded_spans(text)
    assert text[start:end] == "{% if target.type == 'x' %}b{% if y %}c{% endif %}d{% endif %}"


POST_HOOK = """{{ config(post_hook="delete from {{ this }} where a < '{{ x }}' {% if y %}and b{% endif %}") }}"""


def test_a_block_ends_after_the_jinja_held_in_its_strings():
    text = f"{POST_HOOK}\nselect ifnull(a, 'it''s') from t"
    masked = MaskedSql(text)
    assert masked.text == "__jinja_0__\nselect ifnull(a, 'it''s') from t"
    assert masked.restore(masked.text) == text


@pytest.mark.parametrize(
    "block",
    [
        "{{ f('a }} b') }}",
        '{% set q = "{{ x }}" %}',
        r"{{ f('it\'s }}') }}",
        "{{ 'a' ~ \"b\" }}",
        "{{ f({'a': {'b': 1}}) }}",
        "{# it's {{ x }} #}",
    ],
)
def test_the_end_of_a_block(block):
    text = f"{block} from t where a = 'b'"
    masked = MaskedSql(text)
    assert masked.text in (f"{hidden} from t where a = 'b'" for hidden in ("__jinja_0__", "/*__jinjacomment_0__*/"))
    assert masked.restore(masked.text) == text


def test_an_odd_quote_does_not_swallow_the_file():
    text = "{{ it's }} from t where a = 'b' {{ c }}"
    masked = MaskedSql(text)
    assert masked.text == "__jinja_0__ from t where a = 'b' __jinja_1__"
