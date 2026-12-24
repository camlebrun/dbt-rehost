"""Compiles SQL with dbt: to check a translation, or to see what a macro renders."""

from __future__ import annotations

import re

from dbt_portable.probe_base import compile_probe
from dbt_portable.project import ProjectConfig

_PROBE_NAME = "_probe_rewrites"


def compile_check(config: ProjectConfig, rewrites: list[dict[str, str]]) -> list[bool]:
    """For each rewrite (dialect -> SQL, source first), whether each dialect compiles
    to exactly its own version. One `dbt compile` per dialect, no warehouse.

    This proves the right branch comes out untouched by Jinja. It does not prove that
    the warehouse computes the same value: that takes a real execution.
    """
    # Generated SQL such as `{{` or `{#` would be run by Jinja, and could break the
    # whole probe: refused up front.
    results = [not any(mark in sql for sql in rewrite.values() for mark in ("{{", "{%", "{#")) for rewrite in rewrites]
    dialects = list(dict.fromkeys(d for rewrite in rewrites for d in rewrite))
    blocks = []
    for i, rewrite in enumerate(rewrites):
        if not results[i]:
            continue
        source, *targets = rewrite
        branches = "".join(
            "{% " + ("if" if n == 0 else "elif") + f" target.type == '{d}' %}}" + rewrite[d] for n, d in enumerate(targets)
        )
        blocks.append(f"/* REWRITE_START:{i} */{branches}{{% else %}}{rewrite[source]}{{% endif %}}/* REWRITE_END:{i} */")
    content = "select 1\n" + "\n".join(blocks) + "\n"

    for dialect in dialects:
        compiled = compile_probe(config, _PROBE_NAME, content, dialect, error_label="rewrites").sql
        for i, rewrite in enumerate(rewrites):
            source = next(iter(rewrite))
            m = re.search(rf"/\* REWRITE_START:{i} \*/(.*?)/\* REWRITE_END:{i} \*/", compiled, re.DOTALL)
            results[i] = results[i] and bool(m) and m.group(1) == rewrite.get(dialect, rewrite[source])  # type: ignore[union-attr]
    return results


def render_calls(config: ProjectConfig, calls: list[str], dialect: str) -> list[str | None]:
    """The SQL each Jinja call (`dbt.cast('a', ...)`) renders to on `dialect`, from one
    `dbt compile`. None when that SQL would be read as Jinja once in a model."""
    blocks = [f"/* CALL_START:{i} */{{{{ {call} }}}}/* CALL_END:{i} */" for i, call in enumerate(calls)]
    try:
        content = "select 1\n" + "\n".join(blocks) + "\n"
        compiled = compile_probe(config, _PROBE_NAME, content, dialect, error_label="macros").sql
    except RuntimeError:
        # A macro can refuse its arguments (`datediff` by isoweek on Postgres): it must not
        # take the others down with it.
        if len(calls) == 1:
            return [None]
        half = len(calls) // 2
        return render_calls(config, calls[:half], dialect) + render_calls(config, calls[half:], dialect)
    rendered: list[str | None] = []
    for i in range(len(calls)):
        m = re.search(rf"/\* CALL_START:{i} \*/(.*?)/\* CALL_END:{i} \*/", compiled, re.DOTALL)
        sql = m.group(1).strip() if m else ""
        rendered.append(sql if sql and not any(mark in sql for mark in ("{{", "{%", "{#")) else None)
    return rendered
