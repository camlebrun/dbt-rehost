from __future__ import annotations

from dbt_portable import contract_consistency as cc


def test_bare_decimal_passthrough_detected_and_fixed(tmp_path):
    (tmp_path / "macros").mkdir()
    sql = tmp_path / "a.sql"
    sql.write_text("select\n    price,\n    stg.price\nAS fuel_price\nfrom stg\n", encoding="utf-8")
    yml = tmp_path / "a.yml"
    yml.write_text(
        "models:\n  - name: a\n    columns:\n      - name: fuel_price\n        data_type: decimal\n",
        encoding="utf-8",
    )

    findings = cc.collect([sql], tmp_path / "macros")
    assert any("bare passthrough" in f.kind for f in findings)

    changed = cc.apply_fixes([sql], tmp_path / "macros")
    changed_paths = {p for p, _, _ in changed}
    assert sql in changed_paths


def test_agg_uncast_detected_and_fixed(tmp_path):
    (tmp_path / "macros").mkdir()
    sql = tmp_path / "agg.sql"
    sql.write_text(
        "select\n    station_id,\n    round(avg(price), 3) AS avg_fuel_price\nfrom stg\ngroup by 1\n",
        encoding="utf-8",
    )
    yml = tmp_path / "agg.yml"
    yml.write_text(
        "models:\n  - name: agg\n    columns:\n      - name: avg_fuel_price\n        data_type: decimal\n",
        encoding="utf-8",
    )

    findings = cc.collect([sql], tmp_path / "macros")
    assert any("uncast aggregate" in f.kind for f in findings)

    changed = cc.apply_fixes([sql], tmp_path / "macros")
    updated = {p: u for p, _, u in changed}[sql]
    assert "dbt.safe_cast" in updated
    assert "translate_type('numeric')" in updated


def test_default_precision_flagged_for_bare_decimal_column(tmp_path):
    (tmp_path / "macros").mkdir()
    sql = tmp_path / "b.sql"
    sql.write_text(
        "select\n    {{ dbt.safe_cast('x', 'decimal') }} AS fuel_price\nfrom stg\n",
        encoding="utf-8",
    )
    yml = tmp_path / "b.yml"
    yml.write_text(
        "models:\n  - name: b\n    columns:\n      - name: fuel_price\n"
        "        data_type: \"{{ 'decimal' if target.type == 'duckdb' else 'decimal' }}\"\n",
        encoding="utf-8",
    )

    findings = cc.collect([sql], tmp_path / "macros")
    assert any("DuckDB warns on any unqualified precision" in f.kind for f in findings)


def test_no_findings_for_already_qualified_column(tmp_path):
    (tmp_path / "macros").mkdir()
    sql = tmp_path / "c.sql"
    sql.write_text(
        "select\n    {{ dbt.safe_cast('x', api.Column.translate_type('numeric')) }} AS fuel_price\nfrom stg\n",
        encoding="utf-8",
    )
    yml = tmp_path / "c.yml"
    yml.write_text(
        "models:\n  - name: c\n    columns:\n      - name: fuel_price\n"
        "        data_type: \"{{ 'decimal(18,3)' if target.type == 'duckdb' else 'decimal' }}\"\n",
        encoding="utf-8",
    )

    findings = cc.collect([sql], tmp_path / "macros")
    assert findings == []


def test_collect_skips_sql_with_no_matching_yml(tmp_path):
    (tmp_path / "macros").mkdir()
    sql = tmp_path / "orphan.sql"
    sql.write_text("select price AS fuel_price\n", encoding="utf-8")
    assert cc.collect([sql], tmp_path / "macros") == []


def test_collect_skips_yml_with_no_decimal_columns(tmp_path):
    (tmp_path / "macros").mkdir()
    sql = tmp_path / "d.sql"
    sql.write_text("select price AS fuel_price\n", encoding="utf-8")
    yml = tmp_path / "d.yml"
    yml.write_text(
        "models:\n  - name: d\n    columns:\n      - name: fuel_price\n        data_type: string\n",
        encoding="utf-8",
    )
    assert cc.collect([sql], tmp_path / "macros") == []


def test_text_overrides_used_instead_of_disk_content(tmp_path):
    (tmp_path / "macros").mkdir()
    sql = tmp_path / "e.sql"
    sql.write_text("select\n    other_col,\n    price\nAS fuel_price\nfrom stg\n", encoding="utf-8")
    yml = tmp_path / "e.yml"
    yml.write_text(
        "models:\n  - name: e\n    columns:\n      - name: fuel_price\n        data_type: string\n",
        encoding="utf-8",
    )
    # text_overrides claims this column is decimal-typed even though disk says string
    overrides = {
        yml: "models:\n  - name: e\n    columns:\n      - name: fuel_price\n        data_type: decimal\n"
    }
    findings = cc.collect([sql], tmp_path / "macros", text_overrides=overrides)
    assert any("bare passthrough" in f.kind for f in findings)


def test_decimal_for_another_target_is_not_a_decimal_contract():
    from dbt_portable.cli import _checks_contracts
    from dbt_portable.contract_consistency import DECIMAL_TYPE_MENTIONED_PATTERN as bare

    assert bare.search("data_type: decimal") and bare.search("data_type: numeric  # exact")
    assert bare.search("data_type: \"{{ 'decimal' if target.type == 'duckdb' else 'numeric' }}\"")
    postgres_only = "{{ 'DOUBLE' if target.type == 'duckdb' else 'decimal' if target.type == 'postgres' else 'float64' }}"
    assert not bare.search(f'data_type: "{postgres_only}"')
    # What the check writes has no `target.type` condition.
    assert _checks_contracts("bigquery", ["duckdb"]) and not _checks_contracts("bigquery", ["duckdb", "trino"])
