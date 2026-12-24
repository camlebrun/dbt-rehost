"""Types of the columns, read in the source database for each model: its inputs, its CTEs and its result.

No row is read: every query is wrapped in `where false limit 0`. The other commands use the file this
writes and stay offline. What the database didn't describe is unknown, never guessed.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess  # nosec B404
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.tokens import TokenType

from dbt_portable.catalog import kind
from dbt_portable.project import ProjectConfig

TYPES_FILE = Path(".dbt_portable") / "types.json"
_VERSION = 1
_PROBE_NAME = "_probe_column_types"
_MARK = "DBT_PORTABLE_TYPES"

#: How to ask for the types of `sql`, where dbt's own answer loses some.
_ASK = {
    # psycopg2 says LONGINTEGER for a bigint.
    "postgres": """
{%- set names = adapter.get_column_schema_from_query(get_empty_subquery_sql(sql)) | map(attribute='name') | list -%}
{%- set typeof = [] -%}
{%- for n in names %}{% do typeof.append('pg_typeof(x.' ~ adapter.quote(n) ~ ')::text') %}{% endfor -%}
{%- set row = run_query('select ' ~ typeof | join(', ') ~ ' from (select 1) o left join (select * from (\n' ~ sql
    ~ '\n) y limit 0) x on true').rows[0] -%}
{%- for n in names %}{% do columns.append([n, row[loop.index0]]) %}{% endfor -%}""",
}
_ASK_DBT = """
{%- for c in adapter.get_column_schema_from_query(get_empty_subquery_sql(sql)) -%}
{% do columns.append([c.name, c.data_type]) %}{% endfor -%}"""


@dataclass(frozen=True)
class Queries:
    """What to describe for one model."""

    inputs: list[str]
    #: Each CTE, then the result.
    others: list[str]
    #: Names given again where the database isn't asked: in a subquery, a lambda, a field.
    redefined: set[str]


@dataclass
class Outcome:
    #: Model path -> its entry in the file.
    models: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Model path -> why its types aren't all known.
    failures: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class WarehouseTypes:
    project_dir: Path
    models: dict[str, dict[str, str]] = field(default_factory=dict)
    #: Models whose file or macros changed since their types were read.
    changed: list[str] = field(default_factory=list)

    def of(self, path: Path) -> dict[str, str] | None:
        """Lower-case name -> kind. None for a file that was never described."""
        if not path.is_relative_to(self.project_dir):
            return None
        return self.models.get(path.relative_to(self.project_dir).as_posix())


# -- what to ask ------------------------------------------------------------------


def queries(sql: str, dialect: str) -> Queries | None:
    """None when sqlglot can't read the compiled SQL."""
    sql = sql.strip().rstrip(";")
    try:
        tree = sqlglot.parse_one(sql, read=dialect)
        tokens = sqlglot.tokenize(sql, read=dialect)
    except SqlglotError:
        return None
    if not isinstance(tree, exp.Query):
        return None
    with_ = tree.args.get("with_")
    ctes = [cte for cte in with_.expressions if isinstance(cte.this, exp.Query)] if with_ else []
    every_cte = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    inputs = []
    for table in tree.find_all(exp.Table):
        if table.name.lower() in every_cte and not table.db:
            continue
        alone = table.copy()
        for extra in ("alias", "joins", "pivots", "sample", "laterals"):
            alone.set(extra, None)
        # The project's own SQL, sent back to the database it is written for.
        inputs.append(f"select * from {alone.sql(dialect)}")  # nosec B608
    head = ""
    if ctes:
        depth = 0
        for token in tokens:
            if depth == 0 and token.token_type is TokenType.SELECT:
                break
            if token.token_type is TokenType.L_PAREN:
                depth += 1
            elif token.token_type is TokenType.R_PAREN:
                depth -= 1
                head = sql[: token.end + 1] if depth == 0 else head
    others = [f"{head} select * from {cte.args['alias'].this.sql(dialect)}" for cte in ctes]  # nosec B608
    return Queries(sorted(set(inputs), key=inputs.index), [*others, sql], _redefined(tree, ctes))


def _redefined(tree: exp.Expr, ctes: list[exp.CTE]) -> set[str]:
    described: set[int] = set()
    pending: list[Any] = [tree, *(cte.this for cte in ctes)]
    while pending:
        query = pending.pop()
        if isinstance(query, exp.SetOperation):
            pending += [query.left, query.right]
        elif isinstance(query, exp.Select):
            described |= {id(e) for e in query.expressions}
    own = {id(cte.args["alias"]) for cte in ctes}
    relations = {r.alias_or_name.lower() for r in tree.find_all(exp.Table, exp.Subquery, exp.CTE, exp.Unnest, exp.Lateral)}
    names: set[str] = set()
    for node in tree.walk():
        if isinstance(node, exp.Alias) and id(node) not in described:
            names.add(node.alias)
        elif isinstance(node, exp.Aliases):
            names |= {a.name for a in node.args["aliases"]}
        elif isinstance(node, exp.TableAlias) and id(node) not in own:
            names |= {c.name for c in node.columns}
        elif isinstance(node, (exp.Lambda, exp.Pivot)):
            parameters = node.expressions if isinstance(node, exp.Lambda) else node.find_all(exp.Identifier)
            names |= {p.name for p in parameters}
        elif isinstance(node, exp.Dot) or (isinstance(node, exp.Column) and node.table and node.table.lower() not in relations):
            names.add(node.name)
    return {n.lower() for n in names if n}


# -- asking -----------------------------------------------------------------------


def _dbt_compile(config: ProjectConfig, dialect: str, target_path: str, select: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603 B607 — fixed args, no shell
        [
            *("dbt", "--log-format", "text", "--no-use-colors", "compile", "--target", config.resolve_target_name(dialect)),
            *("--target-path", target_path, "--no-populate-cache"),
            *(["--select", *select] if select else []),
        ],
        cwd=config.project_dir,
        capture_output=True,
        text=True,
    )


def _failed(config: ProjectConfig, dialect: str, done: subprocess.CompletedProcess[str]) -> RuntimeError:
    return RuntimeError(f"`dbt compile --target {config.resolve_target_name(dialect)}` failed:\n{done.stdout}\n{done.stderr}")


def _literal(text: str) -> str:
    """A Jinja string that holds nothing Jinja or dbt could read as its own."""
    return "'" + "".join(c if c.isascii() and (c.isalnum() or c in " _.,") else f"\\U{ord(c):08x}" for c in text) + "'"


@dataclass
class _Ask:
    """The queries of one model, and what it reads."""

    queries: list[str]
    #: (database, schema, name) of each relation that must exist.
    relations: list[tuple[str | None, str, str]]


def _probe_sql(dialect: str, asks: list[_Ask]) -> str:
    # One `do log` per query, before and after: a refused query stops dbt, and the log says which one.
    blocks = [f"{{%- do run_query('select 1') -%}}{{%- do log('{_MARK} ready', info=True) -%}}{{%- set seen = [] -%}}"]
    for i, ask in enumerate(asks):
        blocks.append(
            f"{{%- set absent = [] -%}}{{%- for r in fromjson({_literal(json.dumps(ask.relations))}) -%}}"
            "{%- if adapter.get_relation(r[0], r[1], r[2]) is none %}{% do absent.append(r[2]) %}{% endif -%}{%- endfor -%}"
            f"{{%- if absent -%}}{{%- do log('{_MARK} absent {i} ' ~ tojson(absent), info=True) -%}}{{%- else -%}}"
        )
        for j, sql in enumerate(ask.queries):
            blocks.append(
                f"{{%- set sql = {_literal(sql)} -%}}{{%- if sql not in seen -%}}{{%- do seen.append(sql) -%}}"
                f"{{%- do log('{_MARK} ask {i} {j}', info=True) -%}}{{%- set columns = [] -%}}{_ASK.get(dialect, _ASK_DBT)}"
                f"{{%- do log('{_MARK} got {i} ' ~ tojson(columns), info=True) -%}}{{%- endif -%}}"
            )
        blocks.append("{%- endif -%}")
    return "select 1 as a\n{%- if execute -%}\n" + "\n".join(blocks) + "\n{%- endif -%}\n"


def _describe(
    config: ProjectConfig, dialect: str, target_path: str, asks: dict[str, _Ask]
) -> tuple[dict[str, list[list[str]]], dict[str, str]]:
    """(query -> its columns, model -> why it has none)."""
    answers: dict[str, list[list[str]]] = {}
    failures: dict[str, str] = {}
    probe = config.project_dir / "models" / f"{_PROBE_NAME}.sql"
    while True:
        left = {
            path: _Ask(missing, ask.relations)
            for path, ask in asks.items()
            if path not in failures and (missing := [q for q in ask.queries if q not in answers])
        }
        if not left:
            return answers, failures
        paths, now = list(left), list(left.values())
        try:
            probe.write_text(_probe_sql(dialect, now), encoding="utf-8")
            done = _dbt_compile(config, dialect, target_path, [_PROBE_NAME])
        finally:
            probe.unlink(missing_ok=True)
        current: str | None = None
        ready = False
        for what, i, rest in re.findall(rf"{_MARK} (\w+) ?(\d*) ?(.*)", done.stdout):
            ready = ready or what == "ready"
            if what == "absent":
                failures[paths[int(i)]] = f"not built in the database: {', '.join(json.loads(rest))}"
            elif what == "ask":
                current = now[int(i)].queries[int(rest)]
            elif what == "got" and current is not None:
                answers[current], current = json.loads(rest), None
        if done.returncode == 0:
            return answers, failures
        if not ready or current is None:  # not a refused query: no connection, a broken project...
            raise _failed(config, dialect, done)
        reason = _reason(done.stdout)
        failures |= {path: reason for path, ask in left.items() if current in ask.queries}


def _reason(output: str) -> str:
    lines = [re.sub(r"^\d\d:\d\d:\d\d\s*", "", line).strip() for line in output.splitlines() if _MARK not in line]
    start = next((i for i, line in enumerate(lines) if "Error" in line), 0)
    return " ".join(line for line in lines[start:] if line)[:300]


# -- the file -----------------------------------------------------------------------


def digests(project_dir: Path, paths: list[str]) -> dict[str, str]:
    """What decides the compiled SQL of a model: its file, and the project's macros it calls."""
    found = {}
    for path in sorted(paths):
        file = project_dir / path
        found[path] = hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else ""
    return found


def _macro_files(node: dict[str, Any], manifest: dict[str, Any], package: str) -> set[str]:
    files, seen, pending = set(), set(), list(node["depends_on"]["macros"])
    while pending:
        name = pending.pop()
        macro = manifest["macros"].get(name)
        if name in seen or macro is None:
            continue
        seen.add(name)
        pending += macro["depends_on"]["macros"]
        if macro["package_name"] == package:
            files.add(Path(macro["original_file_path"]).as_posix())
    return files


def read(config: ProjectConfig, dialect: str, models: list[str] | None = None) -> Outcome:
    """Asks the database, and stores the answer. `models`: only these, the others are kept."""
    outcome = Outcome()
    with tempfile.TemporaryDirectory() as target_path:
        done = _dbt_compile(config, dialect, target_path, models or [])
        if done.returncode:
            raise _failed(config, dialect, done)
        manifest = json.loads((Path(target_path) / "manifest.json").read_text(encoding="utf-8"))
        package = manifest["metadata"]["project_name"]
        nodes = manifest["nodes"]
        asks: dict[str, _Ask] = {}
        for node in nodes.values():
            own = node["resource_type"] == "model" and node["package_name"] == package and node["language"] == "sql"
            if not own or not node.get("compiled_code"):
                continue
            path = Path(node["original_file_path"]).as_posix()
            asked = queries(node["compiled_code"], dialect)
            if asked is None:
                outcome.failures[path] = f"its compiled SQL can't be read as {dialect}"
                continue
            # An ephemeral model has no relation: it is a CTE of the compiled SQL.
            parents = [nodes[n] for n in node["depends_on"]["nodes"] if nodes.get(n, {}).get("relation_name")]
            asks[path] = _Ask(
                [*asked.inputs, *asked.others], [(p.get("database"), p["schema"], p["alias"]) for p in parents]
            )
            outcome.models[path] = {
                "files": digests(config.project_dir, [path, *_macro_files(node, manifest, package)]),
                "columns": {},
                "redefined": sorted(asked.redefined),
            }
        answers, failures = _describe(config, dialect, target_path, asks)
        outcome.failures |= failures

    for path, ask in asks.items():
        if path in failures:
            continue
        types: dict[str, set[str]] = {}
        for query in ask.queries:
            for name, type_name in answers[query]:
                types.setdefault(name.lower(), set()).add(str(type_name))
        outcome.models[path]["columns"] = {name: sorted(types[name]) for name in sorted(types)}
    for path in outcome.failures:
        outcome.models.pop(path, None)
    if outcome.models:
        _save(config.project_dir, dialect, outcome, keep_others=bool(models))
    return outcome


def _stored(project_dir: Path) -> dict[str, Any] | None:
    path = project_dir / TYPES_FILE
    if not path.exists():
        return None
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        if document["version"] == _VERSION:
            return document
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise RuntimeError(f"{path} can't be read: run `dbt-portable types` again, or delete it.")


def _save(project_dir: Path, dialect: str, outcome: Outcome, keep_others: bool) -> None:
    before = _stored(project_dir) if keep_others else None
    kept = before["models"] if before and before["source"] == dialect else {}
    models = {p: m for p, m in {**kept, **outcome.models}.items() if p not in outcome.failures}
    path = project_dir / TYPES_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"version": _VERSION, "source": dialect, "models": dict(sorted(models.items()))}
    path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def kinds(entry: dict[str, Any], dialect: str) -> dict[str, str]:
    """The names with one kind in this model, and that nothing gives again unseen."""
    known = {}
    for name, types in entry["columns"].items():
        found = {kind(t, dialect) for t in types}
        only = next(iter(found)) if len(found) == 1 else None
        if only and name not in entry["redefined"]:
            known[name] = only
    return known


def load(project_dir: Path, dialect: str) -> WarehouseTypes:
    """The stored types. A model changed since has none: unknown, not stale."""
    document = _stored(project_dir)
    if document is None or document["source"] != dialect:
        return WarehouseTypes(project_dir)
    models, changed = {}, []
    for path, entry in document["models"].items():
        same = digests(project_dir, list(entry["files"])) == entry["files"]
        models[path] = kinds(entry, dialect) if same else {}
        if not same:
            changed.append(path)
    return WarehouseTypes(project_dir, models, changed)
