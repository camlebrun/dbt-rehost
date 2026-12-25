"""The types read in the source database: what is asked, what is kept, and what stays unknown."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from dbt_portable import warehouse_types
from dbt_portable.catalog import kind
from dbt_portable.cli import main
from dbt_portable.project import load_project_config
from dbt_portable.sql_rewriter import Macro, SqlRewriter


def test_any_number_of_snowflake_is_not_an_integer():
    """The connector says FIXED for an integer and for a decimal: a guess could change a value."""
    assert kind("FIXED", "snowflake") is None
    assert kind("NUMBER(38,0)", "snowflake") == "int64" and kind("NUMBER(28,6)", "snowflake") == "numeric"


def test_inputs_ctes_and_result_are_described():
    sql = 'with a as (select cast(d as date) as d from "raw"."t"), b as (select * from a) select d from b join s.u using (d)'
    asked = warehouse_types.queries(sql, "duckdb")
    assert sorted(asked.inputs) == ['select * from "raw"."t"', "select * from s.u"]
    head = sql[: sql.index(" select d from b")]
    assert asked.others == [f"{head} select * from a", f"{head} select * from b", sql]


@pytest.mark.parametrize(
    ("sql", "hidden"),
    [
        ("select d from (select cast(x as date) as d from t) q", {"d"}),  # nobody describes a subquery
        ("select cast(x as date) as d from t", set()),
        ("with a as (select 1 as d union all select 2 as d) select d as e from a", set()),
        ("with a as (with b as (select 1 as d) select d from b) select * from a", {"d"}),
        ("select u from t, unnest(t.l) as x(u)", {"u"}),
        ("select payload.d from t", {"d"}),  # a field, not the column of the same name
        ("select t.d from t", set()),
        ("select list_transform(l, d -> d + 1) as r from t", {"d"}),
    ],
)
def test_a_name_the_database_does_not_describe_is_unknown(sql, hidden):
    assert warehouse_types.queries(sql, "duckdb").redefined == hidden


def test_sql_that_cannot_be_read_is_not_described():
    assert warehouse_types.queries("select from from )", "duckdb") is None


def _stored(project: Path, columns: dict, redefined=(), source="duckdb") -> Path:
    model = project / "models" / "a.sql"
    model.parent.mkdir(exist_ok=True)
    model.write_text("select 1")
    entry = {"files": warehouse_types.digests(project, ["models/a.sql"]), "columns": columns, "redefined": list(redefined)}
    path = project / warehouse_types.TYPES_FILE
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"version": 1, "source": source, "models": {"models/a.sql": entry}}))
    return model


def test_a_name_with_two_types_in_the_model_is_unknown(tmp_path):
    columns = {"d": ["DATE"], "station_id": ["VARCHAR", "BIGINT"], "q": ["INTEGER", "BIGINT"], "x": ["DATE"]}
    model = _stored(tmp_path, columns, ["x"])
    known = warehouse_types.load(tmp_path, "duckdb")
    assert known.of(model) == {"d": "date", "q": "int64"}
    assert known.of(tmp_path / "models" / "b.sql") is None
    assert known.changed == []


def test_the_types_of_a_model_changed_since_are_not_used(tmp_path):
    model = _stored(tmp_path, {"d": ["DATE"]})
    model.write_text("select 2")
    known = warehouse_types.load(tmp_path, "duckdb")
    assert known.of(model) == {} and known.changed == ["models/a.sql"]


@pytest.mark.parametrize("content", ["not json", "[]", '{"version": 99}'])
def test_a_file_that_cannot_be_read_is_an_error(tmp_path, content):
    path = tmp_path / warehouse_types.TYPES_FILE
    path.parent.mkdir()
    path.write_text(content)
    with pytest.raises(RuntimeError, match="dbt-portable types"):
        warehouse_types.load(tmp_path, "duckdb")


def test_the_types_of_another_source_are_not_used(tmp_path):
    model = _stored(tmp_path, {"d": ["DATE"]}, source="trino")
    assert warehouse_types.load(tmp_path, "duckdb").of(model) is None


def test_each_model_uses_its_own_types(tmp_path):
    a, b = tmp_path / "a.sql", tmp_path / "b.sql"
    types = {a: {"d": "date"}, b: {}}
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter(
        "trino", ["postgres"], lambda name: macro, False, lambda r: [True] * len(r), types={"d": "date"}, model_types=types.get
    )
    # `as d` hides the type of a catalog, not the one the database gave for this very model.
    sql = "with c as (select cast(x as date) as d from t) select date_trunc('month', d) as r from c"
    tool.reading(a)
    assert "AS DATE)" in tool.fix(sql)
    tool.reading(b)
    assert "AS DATE)" not in tool.fix(sql)
    tool.reading(tmp_path / "c.sql")
    assert "AS DATE)" not in tool.fix(sql)


@pytest.fixture
def project(make_project, tmp_path):
    if not shutil.which("dbt"):
        pytest.skip("dbt is not installed")
    folder = make_project(outputs={"dev": {"type": "duckdb", "path": str(tmp_path / "db.duckdb")}})
    models = folder / "models"
    models.mkdir()
    (folder / "macros").mkdir()
    (folder / "macros" / "m.sql").write_text("{% macro day(x) %}cast({{ x }} as date){% endmacro %}")
    (models / "stg.sql").write_text("select '2026-01-05' as raw_day, 7 as station_id, 1.25 as price")
    (models / "fct.sql").write_text(
        "with a as (select {{ day('raw_day') }} as d, cast(station_id as varchar) as station_id from {{ ref('stg') }})\n"
        "select date_trunc('month', d) as m, station_id from a"
    )
    return folder


def test_the_types_are_read_in_the_database(project):
    subprocess.run(["dbt", "run"], cwd=project, check=True, capture_output=True)
    (project / "models" / "later.sql").write_text("select 1 as n")
    (project / "models" / "reads_later.sql").write_text("select * from {{ ref('later') }}")
    (project / "models" / "not_built.sql").write_text("select * from {{ ref('stg') }} join nowhere.t using (price)")
    before = {p: p.read_bytes() for p in project.rglob("*.sql") if "target" not in p.parts}
    outcome = warehouse_types.read(load_project_config(project), "duckdb")
    assert set(outcome.failures) == {"models/not_built.sql", "models/reads_later.sql"}
    assert "nowhere" in outcome.failures["models/not_built.sql"]
    assert "_probe" not in outcome.failures["models/not_built.sql"]
    assert outcome.failures["models/reads_later.sql"] == "not built in the database: later"
    known = warehouse_types.load(project, "duckdb")
    assert known.of(project / "models" / "fct.sql") == {"raw_day": "string", "price": "numeric", "d": "date", "m": "timestamp"}
    assert {p: p.read_bytes() for p in project.rglob("*.sql") if "target" not in p.parts} == before

    (project / "macros" / "m.sql").write_text("{% macro day(x) %}cast({{ x }} as timestamp){% endmacro %}")
    assert warehouse_types.load(project, "duckdb").changed == ["models/fct.sql"]


def test_a_database_out_of_reach_is_an_error(project):
    profiles = project / "profiles.yml"
    profiles.write_text(profiles.read_text().replace("db.duckdb", "missing/db.duckdb"))
    with pytest.raises(RuntimeError, match="dbt compile"):
        warehouse_types.read(load_project_config(project), "duckdb")


def test_a_project_written_in_another_dialect_is_said(project, capsys):
    """BigQuery's SQL read as DuckDB, and nothing built: the command says what to check, and writes nothing."""
    for model in (project / "models").glob("*.sql"):
        model.unlink()
    (project / "models" / "stg.sql").write_text("select `status` from {{ ref('raw') }}")
    (project / "models" / "raw.sql").write_text("select r'a' as `status`")
    assert main(["--project-dir", str(project), "types", "--dialect-input", "duckdb"]) == 1
    shown = " ".join(capsys.readouterr().out.split())
    assert "can't be read as duckdb" in shown and "dialect of its SQL today" in shown and "dbt build --target dev" in shown
    assert not (project / warehouse_types.TYPES_FILE).exists()
