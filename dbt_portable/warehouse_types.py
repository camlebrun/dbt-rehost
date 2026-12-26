"""Types of the columns, read in the source database for each model: its inputs, its CTEs and its result.

No row is read: every query is wrapped in `where false limit 0`. dbt works on a copy of the project, so
nothing is left in it. What the database didn't describe is unknown, never guessed.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess  # nosec B404
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.tokens import TokenType

from dbt_portable.catalog import kind
from dbt_portable.converted import mirror_project
from dbt_portable.probe_base import run_dbt
from dbt_portable.project import ProjectConfig, ProjectConfigError

TYPES_FILE = Path(".dbt_portable") / "types.json"
_VERSION = 1
_PROBE_NAME = "_probe_column_types"
_MARK = "DBT_PORTABLE_TYPES"
#: Seconds a command waits for the types. `dbt-portable types` has no limit.
TIMEOUT = 120.0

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
    #: The models a command reads. Empty when their types don't matter: from BigQuery.
    asked: list[str] = field(default_factory=list)
    #: Those without types -> why.
    unknown: dict[str, str] = field(default_factory=dict)
    #: How to know them.
    to_do: str = ""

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


class NoAnswer(RuntimeError):
    """dbt or the database didn't answer. `reason` is the short version."""

    def __init__(self, message: str, reason: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class _Copy:
    """A copy of the project, and until when dbt can work on it."""

    config: ProjectConfig
    dialect: str
    folder: Path
    timeout: float | None
    started: float = field(default_factory=time.monotonic)

    def compile(self, select: list[str]) -> subprocess.CompletedProcess[str]:
        command = ["compile", "--no-populate-cache", *(["--select", *select] if select else [])]
        left = None if self.timeout is None else max(0.01, self.started + self.timeout - time.monotonic())
        try:
            done = run_dbt(self.config, self.folder, self.dialect, command, timeout=left)
        except subprocess.TimeoutExpired:
            reason = f"no answer after {self.timeout:g} s"
            raise NoAnswer(reason, reason) from None
        for shown in {str(self.folder), str(self.folder.resolve())}:  # the user knows their own folder
            done.stdout = done.stdout.replace(shown, str(self.config.project_dir))
        return done

    def failed(self, done: subprocess.CompletedProcess[str]) -> NoAnswer:
        command = f"`dbt compile --target {self.config.resolve_target_name(self.dialect)}` failed"
        return NoAnswer(f"{command}:\n{done.stdout}\n{done.stderr}", f"{command}: {_reason(done.stdout or done.stderr)}")


@contextmanager
def _copy(config: ProjectConfig, dialect: str, timeout: float | None) -> Iterator[_Copy]:
    target = config.resolve_target_name(dialect)
    with tempfile.TemporaryDirectory() as name:
        root = Path(name).resolve()
        # Deep enough for a database in `../`: see below.
        folder = root / "1" / "2" / "3" / "project"
        folder.parent.mkdir(parents=True)
        mirror_project(config.project_dir, folder)
        # The file of a DuckDB database can be anywhere, and its path is relative to the project.
        path = config.profile_outputs[target].get("path")
        if isinstance(path, str) and not os.path.isabs(path):
            real, link = Path(os.path.normpath(config.project_dir / path)), Path(os.path.normpath(folder / path))
            if real.exists() and not link.exists() and link.is_relative_to(root):
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(real)
        yield _Copy(config, dialect, folder, timeout)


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


def _describe(copy: _Copy, asks: dict[str, _Ask]) -> tuple[dict[str, list[list[str]]], dict[str, str]]:
    """(query -> its columns, model -> why it has none)."""
    answers: dict[str, list[list[str]]] = {}
    failures: dict[str, str] = {}
    probe = copy.folder / "models" / f"{_PROBE_NAME}.sql"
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
            probe.write_text(_probe_sql(copy.dialect, now), encoding="utf-8")
            done = copy.compile([_PROBE_NAME])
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
            raise copy.failed(done)
        reason = _reason(done.stdout)
        failures |= {path: reason for path, ask in left.items() if current in ask.queries}


def _reason(output: str) -> str:
    lines = [re.sub(r"^\d\d:\d\d:\d\d\s*", "", line).strip() for line in output.splitlines() if _MARK not in line]
    start = next((i for i, line in enumerate(lines) if "Error" in line), 0)
    text = " ".join(line for line in lines[start:] if line)
    return re.sub(rf"^Runtime Error (.*?) in model {_PROBE_NAME} \(\S+\)", r"\1:", text)[:300]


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


def _ask(config: ProjectConfig, dialect: str, select: list[str], timeout: float | None = None) -> Outcome:
    """Asks the database. Nothing is written in the project. `select`: only these, as dbt names them."""
    outcome = Outcome()
    with _copy(config, dialect, timeout) as copy:
        done = copy.compile(select)
        if done.returncode:
            raise copy.failed(done)
        manifest = json.loads((copy.folder / "target" / "manifest.json").read_text(encoding="utf-8"))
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
        answers, failures = _describe(copy, asks)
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
    return outcome


def read(config: ProjectConfig, dialect: str, models: list[str] | None = None) -> Outcome:
    """Asks the database, and stores the answer. `models`: only these, the others are kept."""
    outcome = _ask(config, dialect, models or [])
    if outcome.models:
        _save(config.project_dir, dialect, outcome, keep_others=bool(models))
    return outcome


def for_command(
    config: ProjectConfig,
    dialect: str,
    files: list[Path],
    *,
    write: bool,
    offline: bool = False,
    timeout: float = TIMEOUT,
    before_asking: Callable[[int], None] = lambda missing: None,
) -> WarehouseTypes:
    """The types of these models, asked for those that have none. Never an error when nobody answers:
    their types are unknown, with the reason. `write`: keep the answers in the file."""
    stored = load(config.project_dir, dialect)
    if dialect == "bigquery":  # its rewrites don't use the types of the columns
        return stored
    asked = [f.relative_to(config.project_dir).as_posix() for f in files]
    missing = [path for path in asked if path not in stored.models or path in stored.changed]
    if offline or not missing:
        why = {p: "changed since its types were read" if p in stored.changed else "never read" for p in missing}
        unknown = {p: f"{reason}, and --no-types was given" for p, reason in why.items()}
        return replace(stored, asked=asked, unknown=unknown, to_do="Run it again without --no-types.")
    before_asking(len(missing))
    try:
        to_do = f"Build them in {dialect} (`dbt build --target {config.resolve_target_name(dialect)}`), then run this again."
        outcome = _ask(config, dialect, [f"path:{path}" for path in missing], timeout)
    except NoAnswer as exc:
        to_do = f"Check that dbt reaches {dialect}, and that the models are built there. --types-timeout waits longer."
        return replace(stored, asked=asked, unknown=dict.fromkeys(missing, exc.reason), to_do=to_do)
    except (OSError, ValueError, ProjectConfigError) as exc:  # no dbt, no such target in the profile...
        to_do = "`dbt-portable doctor` checks the profile and the adapters."
        return replace(stored, asked=asked, unknown=dict.fromkeys(missing, " ".join(str(exc).split())), to_do=to_do)
    found = {path: entry for path, entry in outcome.models.items() if path in missing}
    if write and found:
        # What couldn't be read again is kept: it describes the project before, and isn't used for a changed file.
        _save(config.project_dir, dialect, Outcome(found), keep_others=True)
    return WarehouseTypes(
        config.project_dir,
        {**stored.models, **{path: kinds(entry, dialect) for path, entry in found.items()}},
        [path for path in stored.changed if path not in found],
        asked,
        {p: outcome.failures.get(p, "dbt doesn't compile it, is it disabled?") for p in missing if p not in found},
        to_do,
    )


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
