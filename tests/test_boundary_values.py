"""Values on the edge of a rounding, run for real: DuckDB gives what decimals give, or the report says to check."""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

import duckdb
import pytest

from dbt_portable.sql_rewriter import ON_THE_EDGE, Macro, SqlRewriter


def half_up(value):
    return value.quantize(Decimal("0.01"), ROUND_HALF_UP)


#: SQL, its x, and what exact decimals give: BigQuery, Postgres and Trino.
EDGES = [
    ("round(x / 2, 2)", "2.01", half_up),
    ("round(x * (1 - 5.0 / 100), 2)", "46.90", half_up),
    ("floor(x / 0.7)", "2.1", math.floor),
    ("ceil(x / 0.7)", "2.1", math.ceil),
    ("cast(x / 2 * 100 as int)", "2.01", lambda value: int(value.quantize(Decimal("1"), ROUND_HALF_UP))),
]
EXACT = {
    "round(x / 2, 2)": Decimal("2.01") / 2,
    "round(x * (1 - 5.0 / 100), 2)": Decimal("46.90") * (1 - Decimal(5) / 100),
    "floor(x / 0.7)": Decimal("2.1") / Decimal("0.7"),
    "ceil(x / 0.7)": Decimal("2.1") / Decimal("0.7"),
    "cast(x / 2 * 100 as int)": Decimal("2.01") / 2 * 100,
}


@pytest.mark.parametrize(("sql", "x", "cut"), EDGES)
def test_a_value_on_the_edge_is_right_or_said(sql, x, cut):
    query = f"select {sql} as r from (select cast('{x}' as decimal(18, 4)) as x) as t"
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter("postgres", ["duckdb"], lambda name: macro, False, lambda r: [True] * len(r), types={"x": "numeric"})
    found = tool.find(query)
    ((got,),) = duckdb.connect().execute(tool.fix(query)).fetchall()

    said = any(ON_THE_EDGE in verdict.caveat for match in found for verdict in match.evidence.values())
    assert said or Decimal(str(got)) == cut(EXACT[sql])
