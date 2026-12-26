"""Converts from any source: SQL proven on the source, converted, executed on the target.

    python conformance/pairs.py                               the 20 pairs, stored in evidence_pairs.json
    python conformance/pairs.py --bigquery                    and the 5 to BigQuery: it queries a real project
    python conformance/pairs.py SOURCE [target ...] [--details]

Development only, and it needs no BigQuery. Two sets of cases: the SQL this tool writes for the
source (evidence.json), and the SQL people write there (natural.yml), whose value comes from the
source. Each with the types of a catalog, and without.

    right     no hand work, right value       manual    left to a human
    loud      no hand work, the engine fails  wrong     no hand work, another value: the worst
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any

import run
import sqlglot
import yaml

from dbt_portable import evidence as ev
from dbt_portable.compile_check import compile_check, render_calls
from dbt_portable.project import load_project_config
from dbt_portable.sql_detector import expression_spans, parse
from dbt_portable.sql_rewriter import ON_THE_EDGE, Macro, SqlRewriter

CASES = yaml.safe_load((run.HERE / "natural.yml").read_text(encoding="utf-8"))
#: What a project has with a catalog, and without.
TYPED = {"types": run.CASES["columns"], "no types": {}}


_SEEN: dict[str, Any] = {}


def _once(scope: Any, ask: Callable[[list], list]) -> Callable[[list], list]:
    """Each question to dbt a single time: starting it is what takes long."""

    def _ask(questions: list) -> list:
        keys = [json.dumps([scope, question], sort_keys=True) for question in questions]
        new = {key: question for key, question in zip(keys, questions, strict=True) if key not in _SEEN}
        if new:
            _SEEN.update(zip(new, ask(list(new.values())), strict=True))
        return [_SEEN[key] for key in keys]

    return _ask


def rewriter(source: str, target: str, types: dict[str, str]) -> SqlRewriter:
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
        compile_check=_once((source, target), lambda rewrites: compile_check(config, rewrites)),
        render_calls=_once(target, lambda calls: render_calls(config, calls, target)),
        types=types,
        only_executed=False,
    )


def originals(source: str) -> dict[str, str]:
    """case -> its query, in the source's SQL."""
    queries = run.statements()
    functions = ev._bundled()[source]["functions"].values()
    proven = {case: sql for f in functions if f["step"] for case, sql in f["cases"].items()}
    return {case: queries[case].replace(case, sql, 1) for case, sql in proven.items()}


def natural(source: str) -> dict[str, str]:
    """The same, for the SQL people write."""
    own = CASES[source]
    rows = [*CASES["common"], *CASES["common_window"], *own["scalar"]]
    groups = [*CASES["common_aggregate"], *own["aggregate"]]
    return {
        **{e: f"select id, {e} as r from src order by id" for e in rows},
        **{e: f"select g, {e} as r from src group by g order by g" for e in groups},
    }


def edges(source: str) -> dict[str, str]:
    """The same everywhere: they are not part of the rates."""
    return {e: f"select id, {e} as r from src order by id" for e in CASES["edges"]}


def is_manual(tool: SqlRewriter, query: str) -> bool:
    return any("manual" in match.support for match in tool.find(query))


def is_said(tool: SqlRewriter, query: str) -> bool:
    """The report asks to check this value towards DuckDB: a difference there isn't a silent one."""
    return any(ON_THE_EDGE in verdict.caveat for match in tool.find(query) for verdict in match.evidence.values())


def assess(source: str, target: str) -> dict[str, dict[str, tuple[str, str, str]]]:
    """set of cases -> case -> (outcome, query on the source, query written)"""
    wanted = {"cases": run.expected(refresh=False), "natural": _on_source(source), "edges": _on_source(source)}
    queries = {"cases": originals(source), "natural": {c: q for c, q in natural(source).items() if c in wanted["natural"]}}
    queries["edges"] = edges(source)
    engine, _ = run.TARGETS[target]()
    done: dict[str, Any] = {}
    outcomes: dict[str, dict] = {}
    for label, types in TYPED.items():
        tool = rewriter(source, target, types)
        tool.prepare([q for some in queries.values() for q in some.values()])
        for kind, some in queries.items():
            result = outcomes[f"{kind}, {label}"] = {}
            for case, query in some.items():
                written = tool.fix(query)
                if is_manual(tool, query):
                    outcome = "manual"
                else:
                    if written not in done:
                        done[written] = run.execute(engine, run.table(target) + written)
                    got, want = done[written], wanted[kind][case]
                    equal = isinstance(got, list) and len(got) == len(want) and all(map(run.same, got, want))
                    said = isinstance(got, list) and not equal and is_said(tool, query)
                    outcome = "right" if equal else "manual" if said else "wrong" if isinstance(got, list) else "loud"
                result[case] = (outcome, query, written)
    return outcomes


@lru_cache(maxsize=8)
def _on_source(source: str) -> dict[str, list]:
    engine, _ = run.ENGINES[source]()
    results = {case: run.execute(engine, run.table(source) + query) for case, query in (natural(source) | edges(source)).items()}
    for case, result in results.items():
        if isinstance(result, str):
            print(f"{source} refuses {case}: {result[:120]}", file=sys.stderr)
    return {case: result for case, result in results.items() if isinstance(result, list)}


def functions(source: str, outcomes: dict[str, dict]) -> set[str]:
    """The functions of the cases that gave the right value, read as the tool reads them."""
    right = {query for cases in outcomes.values() for outcome, query, _ in cases.values() if outcome == "right"}
    found = set()
    for query in right:
        for start, end, _ in expression_spans(sqlglot.tokenize(query, read=source), query, source):
            found.add(ev.executed_key(parse(query[start:end], source)))
    return found - {None}


def _queue(pairs: list[tuple[str, str]]) -> dict[str, dict]:
    results = {}
    for source, target in pairs:
        assessed = assess(source, target)
        results[f"{source} -> {target}"] = {
            kind: {"cases": len(outcomes), **{k: sorted(c for c, o in outcomes.items() if o[0] == k) for k in LEFT}}
            for kind, outcomes in assessed.items()
        }
        results[f"{source} -> {target}"]["functions"] = sorted(functions(source, assessed))
    return results


LEFT = ("manual", "loud", "wrong")


def every_pair(bigquery: bool = False) -> int:
    """One queue per source. Trino has little memory: as a target, it gets a queue of its own."""
    pairs = [(s, t) for s in run.ENGINES for t in run.ENGINES if s != t]
    queues = [[p for p in pairs if p[0] == s and p[1] != "trino"] for s in run.ENGINES]
    queues.append([p for p in pairs if p[1] == "trino"])
    if bigquery:  # it queries a real project: only when asked
        queues.append([(s, "bigquery") for s in run.ENGINES])
    with ProcessPoolExecutor(len(queues)) as pool:
        results = {pair: result for queue in pool.map(_queue, queues) for pair, result in queue.items()}
    seen = {pair: kinds.pop("functions") for pair, kinds in results.items()}
    executed = ev.EVIDENCE_PATH.with_name("executed.json")
    stored = Path(__file__).with_name("evidence_pairs.json")
    if not bigquery:  # what was measured there before stays
        kept = [pair for pair in json.loads(executed.read_text(encoding="utf-8")) if pair.endswith("-> bigquery")]
        seen |= {pair: json.loads(executed.read_text(encoding="utf-8"))[pair] for pair in kept}
        results |= {pair: json.loads(stored.read_text(encoding="utf-8"))["pairs"][pair] for pair in kept}
    seen = dict(sorted(seen.items()))
    text = json.dumps(seen, indent=1, ensure_ascii=False) + "\n"
    executed.write_text(text, encoding="utf-8")
    wrong = 0
    for pair, kinds in sorted(results.items()):
        shares = []
        for kind, r in kinds.items():
            if kind == "functions":
                continue
            left = {k: len(r[k]) for k in LEFT}
            wrong += left["wrong"]
            shares.append(f"{kind} {1 - sum(left.values()) / r['cases']:.0%} ({'/'.join(map(str, left.values()))})")
        print(f"{pair:<25}{' | '.join(shares)}")
    print("right % (manual/loud/wrong)")
    document = {"date": dt.date.today().isoformat(), "pairs": results}
    stored.write_text(
        json.dumps(document, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    return int(wrong > 0)


def main() -> int:
    if not [a for a in sys.argv[1:] if not a.startswith("--")]:
        return every_pair("--bigquery" in sys.argv)
    source, *targets = [a for a in sys.argv[1:] if not a.startswith("--")]
    wrong = 0
    for target in targets or [t for t in run.ENGINES if t != source]:
        for kind, outcomes in assess(source, target).items():
            counts = Counter(outcome for outcome, _, _ in outcomes.values())
            wrong += counts["wrong"]
            shares = ", ".join(f"{counts[k]} {k}" for k in ("right", *LEFT))
            print(f"{source} -> {target}, {kind}: {len(outcomes)} cases, {shares}")
            for outcome, before, after in outcomes.values():
                if "--details" in sys.argv and outcome != "right":
                    print(f"   {outcome:<7}{before}  =>  {after}")
    return int(bool(wrong))


if __name__ == "__main__":
    sys.exit(main())
