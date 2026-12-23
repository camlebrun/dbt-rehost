from __future__ import annotations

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
