"""BigQuery's `partition_by`, which dbt-duckdb refuses."""

from __future__ import annotations

import pytest

from dbt_portable.partitions import PartitionRule, build_partition_rules

DICT = "partition_by={'field': 'day', 'data_type': 'date', 'granularity': 'month'}"


@pytest.mark.parametrize(
    ("config", "left"),
    [
        (f"config(materialized='table', {DICT}, tags=['a'])", "config(materialized='table', tags=['a'])"),
        (f"config(materialized='table', {DICT})", "config(materialized='table')"),
        (f"config({DICT}, tags=['a'])", "config(tags=['a'])"),
        (f"config({DICT})", "config()"),
        (f"config(\n    a='b',\n    {DICT},\n    c='d'\n)", "config(\n    a='b',\n    c='d'\n)"),
        (f"config(\n    a='b',\n    {DICT}\n)", "config(\n    a='b'\n)"),
    ],
)
def test_migrate_removes_it(config, left):
    rule = PartitionRule(["duckdb"], coexist=False)
    text = f"{{{{ {config} }}}}\nselect 1"
    assert rule.fix(text) == f"{{{{ {left} }}}}\nselect 1"
    assert len(rule.find(text)) == 1 and rule.fix(rule.fix(text)) == rule.fix(text)


def test_coexist_keeps_it_for_the_source():
    rule = PartitionRule(["duckdb"], coexist=True)
    fixed = rule.fix(f"{{{{ config({DICT}) }}}}")
    assert fixed == f"{{{{ config(partition_by=(none if target.type == 'duckdb' else {DICT.split('=', 1)[1]})) }}}}"
    assert rule.fix(fixed) == fixed


@pytest.mark.parametrize("sql", ["select sum(a) over (partition by b)", "{{ config(partition_by='day') }}", "{{ config(a={}) }}"])
def test_the_rest_is_left(sql):
    assert PartitionRule(["duckdb"], coexist=False).fix(sql) == sql


def test_only_where_it_is_refused():
    assert build_partition_rules(["postgres", "trino"], coexist=False) == ([], [])


@pytest.mark.parametrize("yml", ["    +partition_by: {field: day}\n", "    partition_by:\n      field: day\n"])
def test_a_yml_file_is_reported(yml):
    _, (rule,) = build_partition_rules(["duckdb"], coexist=False)
    assert len(rule.find(yml)) == 1 and rule.fix(yml) == yml


def test_insert_overwrite_keeps_its_partitions_on_clickhouse():
    text = f"{{{{ config(incremental_strategy='insert_overwrite', {DICT}) }}}}"
    rule = PartitionRule(["clickhouse"], coexist=False)
    assert rule.fix(text) == text and "manual" in rule.find(text)[0].support
    assert "partition_by" not in PartitionRule(["duckdb"], coexist=False).fix(text)
