"""Converts from any source: SQL proven on the source, converted, executed on the target.

    python conformance/pairs.py                               the 20 pairs, stored in evidence_pairs.json
    python conformance/pairs.py SOURCE [target ...] [--details]

Development only, and it needs no BigQuery: each case already has SQL giving the right value on
the source (evidence.json). That SQL is what dbt-portable writes, not what a person would.

    right     no hand work, right value       manual    left to a human
    loud      no hand work, the engine fails  wrong     no hand work, another value: the worst
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import run
import yaml

from dbt_portable import evidence as ev
from dbt_portable.compile_check import compile_check, render_calls
from dbt_portable.project import load_project_config
from dbt_portable.sql_rewriter import Macro, SqlRewriter


def rewriter(source: str, target: str) -> SqlRewriter:
    folder = Path(tempfile.mkdtemp())
    (folder / "models").mkdir()
    (folder / "dbt_project.yml").write_text("name: p\nversion: 1.0.0\nprofile: p\n", encoding="utf-8")
    outputs = {d: {"type": d, **o} for d, o in run.OUTPUTS.items()}
    (folder / "profiles.yml").write_text(yaml.safe_dump({"p": {"target": target, "outputs": outputs}}), encoding="utf-8")
    (folder / "dbt_portable.yml").write_text("connectors: {trino: iceberg}\n", encoding="utf-8")
    config = load_project_config(folder)
    return SqlRewriter(
        source,
        [target],
        lambda name: Macro(True, "compile-verified"),
        coexist=False,
        compile_check=lambda rewrites: compile_check(config, rewrites),
        render_calls=lambda calls: render_calls(config, calls, target),
    )


def originals(source: str) -> dict[str, str]:
    """case -> its query, in the source's SQL."""
    queries = run.statements()
    return {case: queries[case].replace(case, sql, 1) for case, sql in proven(source).items()}


def proven(source: str) -> dict[str, str]:
    functions = ev._bundled()[source]["functions"].values()
    return {case: sql for f in functions if f["step"] for case, sql in f["cases"].items()}


def assess(source: str, target: str) -> dict[str, tuple[str, str, str]]:
    """case -> (outcome, SQL on the source, SQL written)"""
    wanted, before, queries = run.expected(refresh=False), proven(source), originals(source)
    tool = rewriter(source, target)
    tool.prepare(queries.values())
    engine, _ = run.ENGINES[target]()
    outcomes = {}
    for case, original in queries.items():
        written = tool.fix(original)
        if any("manual" in match.support for match in tool.find(original)):
            outcome = "manual"
        else:
            got, want = run.execute(engine, run.table(target) + written), wanted[case]
            equal = isinstance(got, list) and len(got) == len(want) and all(map(run.same, got, want))
            outcome = "right" if equal else "wrong" if isinstance(got, list) else "loud"
        outcomes[case] = (outcome, before[case], written.split(" as r from src")[0])
    return outcomes


def _queue(pairs: list[tuple[str, str]]) -> dict[str, dict]:
    results = {}
    for source, target in pairs:
        outcomes = assess(source, target)
        by_outcome = {k: sorted(c for c, o in outcomes.items() if o[0] == k) for k in ("manual", "loud", "wrong")}
        results[f"{source} -> {target}"] = {"cases": len(outcomes), **by_outcome}
    return results


def every_pair() -> int:
    """One queue per source. Trino has little memory: as a target, it gets a queue of its own."""
    pairs = [(s, t) for s in run.ENGINES for t in run.ENGINES if s != t]
    queues = [[p for p in pairs if p[0] == s and p[1] != "trino"] for s in run.ENGINES]
    queues.append([p for p in pairs if p[1] == "trino"])
    with ProcessPoolExecutor(len(queues)) as pool:
        results = {pair: result for queue in pool.map(_queue, queues) for pair, result in queue.items()}
    for pair, r in sorted(results.items()):
        manual, loud, wrong = (len(r[k]) for k in ("manual", "loud", "wrong"))
        right = r["cases"] - manual - loud - wrong
        print(f"{pair:<25}{right}/{r['cases']} right ({right / r['cases']:.0%}), {manual} manual, {loud} loud, {wrong} wrong")
    document = {"date": dt.date.today().isoformat(), "pairs": results}
    Path(__file__).with_name("evidence_pairs.json").write_text(
        json.dumps(document, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    return int(any(r["wrong"] for r in results.values()))


def main() -> int:
    if len(sys.argv) == 1:
        return every_pair()
    source, *targets = [a for a in sys.argv[1:] if not a.startswith("--")]
    wrong = 0
    for target in targets or [t for t in run.ENGINES if t != source]:
        outcomes = assess(source, target)
        counts = Counter(outcome for outcome, _, _ in outcomes.values())
        wrong += counts["wrong"]
        shares = ", ".join(f"{counts[k]} {k}" for k in ("right", "manual", "loud", "wrong"))
        print(f"{source} -> {target}: {len(outcomes)} cases, {shares}")
        for case, (outcome, before, after) in outcomes.items():
            if "--details" in sys.argv and outcome != "right":
                print(f"   {outcome:<7}{case}: {before}  =>  {after}")
    return int(bool(wrong))


if __name__ == "__main__":
    sys.exit(main())
