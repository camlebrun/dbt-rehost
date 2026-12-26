"""Executes `equivalents.yml` and keeps what gives the same values: dbt_portable/equivalents.json.

    python conformance/equivalents.py [--details] [--bigquery]

Development only, without BigQuery: its values are in expected.json.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import run
import yaml

from dbt_portable import evidence as ev

ENTRIES = yaml.safe_load((run.HERE / "equivalents.yml").read_text(encoding="utf-8"))


def query(entry: dict, sql: str) -> str:
    if entry.get("agg"):
        return f"select g, {sql} as r from src group by g order by g"
    return f"select id, {sql} as r from src order by id"


def on_engine(dialect: str) -> tuple[str, dict[tuple[int, str], list | str]]:
    execute, version = run.TARGETS[dialect]()
    results = {}
    for i, entry in enumerate(ENTRIES):
        for sql in _listed(entry, dialect):
            results[i, sql] = run.execute(execute, run.table(dialect) + query(entry, sql))
    return version, results


def _listed(entry: dict, dialect: str) -> list[str]:
    sql = entry.get(dialect, [])
    return sql if isinstance(sql, list) else [sql]


def carried(lines: list[str], proven: dict[str, list[str]], case: str | None, before: list[dict]) -> dict[str, list[str]]:
    """What an earlier run proved on BigQuery, for this entry only: the same lines on every other engine."""
    entry = {**({"case": case} if case else {}), **proven, "bigquery": lines}
    return {"bigquery": lines} if entry in before else {}


def main() -> int:
    # BigQuery queries a real project: only when asked. Otherwise what was proven there stays.
    engines = run.TARGETS if "--bigquery" in sys.argv else run.ENGINES
    stored = ev.EVIDENCE_PATH.with_name("equivalents.json")
    before = json.loads(stored.read_text(encoding="utf-8")) if stored.exists() else {"entries": [], "engines": {}}
    with ThreadPoolExecutor(len(engines)) as pool:
        seen = dict(zip(engines, pool.map(on_engine, engines), strict=True))
    wanted, kept, refused = run.expected(refresh=False), [], 0
    if unknown := [e["case"] for e in ENTRIES if "case" in e and e["case"] not in wanted]:
        sys.exit(f"not in cases.yml: {unknown}")
    for i, entry in enumerate(ENTRIES):
        case = entry.get("case")
        first = next(d for d in entry if d in run.ENGINES)
        reference = wanted[case] if case else seen[first][1][i, _listed(entry, first)[0]]
        proven: dict[str, list[str]] = {}
        for dialect in engines:
            for sql in _listed(entry, dialect):
                got = seen[dialect][1][i, sql]
                if isinstance(got, list) and isinstance(reference, list) and all(map(run.same, got, reference)):
                    proven.setdefault(dialect, []).append(sql)
                else:
                    refused += 1
                    print(f"{dialect:<11}{sql[:90]}\n{'':<11}got    {str(got)[:170]}\n{'':<11}wanted {str(reference)[:170]}")
        if "bigquery" not in engines and "bigquery" in entry:
            proven.update(carried(_listed(entry, "bigquery"), proven, case, before["entries"]))
        if len(proven) > 1 or (case and proven):
            kept.append({**({"case": case} if case else {}), **proven})
    versions = {d: version for d, (version, _) in seen.items()}
    versions |= {d: v for d, v in before["engines"].items() if d == "bigquery" and d not in versions}
    document = {"date": dt.date.today().isoformat(), "engines": versions, "entries": kept}
    text = json.dumps(document, indent=1, ensure_ascii=False) + "\n"
    stored.write_text(text, encoding="utf-8")
    print(f"{len(kept)} entries kept, {sum(len(v) for e in kept for k, v in e.items() if k != 'case')} lines, {refused} left out")
    return 0


if __name__ == "__main__":
    sys.exit(main())
