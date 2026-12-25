"""Rules for what sql_rewriter.py doesn't cover: YAML literals (properties.yml can't
use the dbt.* macros at all, so they need probed literals) and Jinja already written
in a .sql file.
"""

from __future__ import annotations

import re

from sqlglot import exp
from sqlglot.errors import SqlglotError

from dbt_portable.constants import (
    CONFIDENCE_SQLGLOT,
    DECIMAL_KEEPS_FRACTION,
    SUPPORT_HARDCODED,
    SUPPORT_NO_MACRO,
    SUPPORT_TARGET_TERNARY,
)
from dbt_portable.rules_base import RegexRule, Rule


def _target_ternary(source_type: str, target_types: dict[str, str], coexist: bool = True) -> str:
    """YAML scalar picking the right literal: `"{{ 'a' if target.type == 'x' else 'b' }}"`,
    with one condition per target. `coexist=False` writes the target's literal alone."""
    if not coexist:
        (only,) = target_types.values()
        return only
    branches = "".join(f"'{t}' if target.type == '{dialect}' else " for dialect, t in target_types.items())
    return f"\"{{{{ {branches}'{source_type}' }}}}\""


def build_type_float_rule(coexist: bool) -> Rule:
    """`dbt.type_float()` already in a file. On DuckDB, and only there, it renders a 4-byte
    FLOAT: about 7 significant digits instead of 15."""
    fixed = "('double' if target.type == 'duckdb' else dbt.type_float())" if coexist else "'double'"
    return RegexRule(
        pattern=re.compile(r"dbt\.type_float\(\)"),
        kind="dbt.type_float()",
        describe=lambda m: fixed,
        # Already inside `{{ ... }}`: no braces of its own.
        replacement=lambda m: fixed,
        idempotent_marker="'double' if target.type == 'duckdb' else ",
    )


# Generic, not tied to any specific file/macro: on DuckDB, `/` between a
# DECIMAL/NUMERIC-cast expression and a numeric literal always promotes the
# result to DOUBLE — verified empirically (`CAST(1.5 AS DECIMAL(18,3)) /
# 100000.0` -> DOUBLE, and even `DECIMAL / DECIMAL` -> DOUBLE; DuckDB's `/` is
# true division, like Python 3, regardless of operand types). Any
# `dbt.safe_cast(expr, 'decimal'|'numeric')`/`api.Column.translate_type
# ('numeric')` call immediately followed by `/ <literal>` silently loses the
# cast's precision on DuckDB, breaking any enforced contract declaring that
# column `decimal`/`numeric` — first found in `macros/format_coordinate.sql`,
# but detected/fixed here as the general pattern, not a one-off for that file.
#
# Fixed precision/scale `DECIMAL(18, 6)`, not derived from the matched
# divisor or probed per-column:
# - `18` matches the precision DuckDB already uses for the bare `decimal`
#   keyword elsewhere in this codebase (`CAST(x AS decimal)` -> `DECIMAL(18,3)`,
#   verified empirically) — reusing it keeps every `decimal`-contracted column
#   in this repo on the same precision, rather than introducing a second one.
# - `6` (not the bare-keyword default of `3`) is deliberately wider: this rule
#   fires on a division, and `macros/format_coordinate.sql`'s own case
#   (`raw_int / 100000.0`) needs 5 fractional digits just to preserve the
#   divisor's own scale — `3` would silently truncate that. `6` gives one
#   spare digit of headroom for any future divisor in the same shape without
#   needing a bigger rewrite, without going so wide it risks `DECIMAL(18,6)`
#   overflowing on a large pre-division value (18 total digits, 12 left of
#   the point, comfortably covers this repo's data).
# - This is a blunt, one-size-fits-all choice, not a per-column-measured
#   optimum (unlike CAST_TYPE_CANDIDATES, nothing here is probed against a
#   real compile) — acceptable because this rule only fires on the narrow
#   "cast-then-divide-by-literal" shape, not general decimal casts, so the
#   blast radius of a wrong scale is small and visible (contract fails loudly
#   at `dbt build` time, per SUPPORT_NATIVE's "no ternary needed" guarantee
#   not applying here — worth re-probing if a future case needs a different
#   scale).
def build_decimal_division_rule(coexist: bool) -> Rule:
    """For a DuckDB target. The other dialects keep their expression untouched: their
    own promotion rules were never checked, and `coexist` must not change them."""

    def _describe(m: re.Match) -> str:
        fixed = f"CAST({m.group(0)} AS DECIMAL(18, 6))"
        if not coexist:
            return fixed
        return "{% if target.type != 'duckdb' %}" + m.group(0) + "{% else %}" + fixed + "{% endif %}"

    # `migrate` has already replaced the macro with the SQL it renders.
    native = r"" if coexist else r"|(?i:cast)\((?:[^(){}]|\([^(){}]*\)|\{\{[^{}]*\}\})*?\s(?i:as decimal)\)\s*/\s*[\d.]+"
    return RegexRule(
        pattern=re.compile(
            r"(?<!CAST\()(?:\{\{\s*dbt\.(?:safe_)?cast\([^{}]*?,\s*"
            r"(?:'decimal'|'numeric'|api\.Column\.translate_type\(['\"]numeric['\"]\))\s*\)\s*\}\}"
            r"\s*/\s*[\d.]+" + native + r")",
        ),
        kind="decimal cast immediately divided (DuckDB promotes / to DOUBLE)",
        describe=_describe,
        replacement=_describe,
        support=SUPPORT_HARDCODED,
        confidence=CONFIDENCE_SQLGLOT,
    )


STALE_APPROX_QUANTILE_MEDIAN_RULE = RegexRule(
    # A model may already have gone through an *older* version of
    # APPROX_QUANTILES_OFFSET_RULE's fix, before it special-cased the median
    # (fraction 0.5) case — leaving `approx_quantile(expr, 0.5)` sitting
    # inside an already-committed `{% if target.type == 'bigquery' %}...{%
    # else %}...{% endif %}` wrapper. Other
    # rules skip anything inside that wrapper as already fixed and
    # won't touch it (rewriting from scratch would nest a second `{% if %}`
    # inside the existing one) — this rule targets just the stale inner
    # expression instead, upgrading it in place to `median(expr)` without
    # touching the surrounding ternary.
    pattern=re.compile(r"(?<!dbt\.)\bapprox_quantile\(\s*(?P<expr>[^,()]+?)\s*,\s*0\.5\s*\)", re.IGNORECASE),
    kind="approx_quantile(expr, 0.5) (stale — DuckDB approx_quantile on DECIMAL is unreliable)",
    describe=lambda m: f"median({m.group('expr')})",
    replacement=lambda m: f"median({m.group('expr')})",
    confidence=CONFIDENCE_SQLGLOT,
    inside_guard=True,
)


def _exclude_date_timestamp(bq_types: dict[str, str]) -> dict[str, str]:
    """`date`/`timestamp` are excluded from contract/seed type rewrites: same
    literal valid on both BigQuery and every target dialect probed so far —
    nothing to fix."""
    return {bq: probed for bq, probed in bq_types.items() if bq not in ("date", "timestamp")}


def build_contract_data_type_rule(
    source_types: dict[str, str], target_types: dict[str, dict[str, str]], source: str, coexist: bool
) -> Rule:
    """`data_type:` contract literals. `target_types` is dialect -> probed types."""
    contract_types = _exclude_date_timestamp(source_types)
    # BigQuery projects write the abstract names themselves (`int64`, `string`);
    # elsewhere the column carries the source's own literal.
    written = {name: name for name in contract_types}
    if source != "bigquery":
        written |= {literal.lower(): name for name, literal in contract_types.items()}
    # What the casts of the .sql files become: BigQuery keeps its FLOAT64.
    as_written = source == "bigquery" or not DECIMAL_KEEPS_FRACTION.issuperset([source, *target_types])
    floats = {
        d: types["float64"] if d in DECIMAL_KEEPS_FRACTION else exp.DataType.build("double", nullable=False).sql(d)
        for d, types in target_types.items()
        if "float64" in types
    }

    def _ternary(m: re.Match) -> str:
        name = written[m.group("type").lower()]
        if name == "float64" and as_written:
            return _target_ternary(m.group("type"), floats, coexist)
        return _target_ternary(contract_types[name], {d: types[name] for d, types in target_types.items()}, coexist)

    return RegexRule(
        pattern=re.compile(
            r"^(?P<indent>[ \t]*)data_type:[ \t]*(?P<type>" + "|".join(map(re.escape, written)) + r")[ \t]*$",
            re.IGNORECASE | re.MULTILINE,
        ),
        kind=lambda m: f"data_type: {m.group('type').lower()}",
        describe=_ternary,
        replacement=lambda m: f"{m.group('indent')}data_type: {_ternary(m)}",
        support=SUPPORT_TARGET_TERNARY,
    )


def build_other_contract_types_rules(source: str, targets: list[str], coexist: bool) -> list[Rule]:
    """The contract types dbt has no macro for: `datetime`, `json`, `array<string>`,
    `numeric(10, 2)`... As sqlglot writes them; a wrong one fails the build, it doesn't
    change a value."""

    def _types(written: str) -> dict[str, str] | None:
        try:
            kind = exp.DataType.build(written, dialect=source)
        except SqlglotError:
            return None
        if kind.is_type("userdefined", "unknown", "bigdecimal"):
            return None
        return {t: kind.sql(t) for t in targets}

    def _differs(m: re.Match) -> bool:
        types = _types(m.group("type"))
        written = m.group("type").lower().replace(" ", "")
        return types is None or any(t.lower().replace(" ", "") != written for t in types.values())

    def _value(m: re.Match) -> str:
        value = _target_ternary(m.group("type"), _types(m.group("type")) or {}, coexist)
        return value if value.startswith('"') else f'"{value}"'

    def _replacement(m: re.Match) -> str:
        known = _types(m.group("type")) is not None and _differs(m)
        return f"{m.group('indent')}data_type: {_value(m)}" if known else m.group(0)

    # Only what follows is left to the other rule; quotes are allowed around `array<string>`.
    known = "string|float64|int64|date|timestamp|numeric|bool"
    pattern = re.compile(
        rf"^(?P<indent>[ \t]*)data_type:[ \t]*(?P<q>['\"]?)(?!(?:{known})(?P=q)[ \t]*$)"
        r"(?P<type>[A-Za-z]\w*(?:[ \t]*[(<][^{}'\"\n]*[)>])?)(?P=q)[ \t]*$",
        re.IGNORECASE | re.MULTILINE,
    )
    return [
        RegexRule(
            pattern=pattern,
            kind=lambda m: f"data_type: {m.group('type').lower()}",
            describe=_value,
            replacement=_replacement,
            support=SUPPORT_TARGET_TERNARY,
            confidence=CONFIDENCE_SQLGLOT,
            applies=lambda m: _types(m.group("type")) is not None and _differs(m),
        ),
        RegexRule(
            pattern=pattern,
            kind=lambda m: f"data_type: {m.group('type').lower()}",
            describe=lambda m: "no reliable equivalent of this type, choose one by hand",
            support=SUPPORT_NO_MACRO,
            confidence=CONFIDENCE_SQLGLOT,
            fixable=False,
            applies=lambda m: _types(m.group("type")) is None,
        ),
    ]


def build_seed_column_type_rules(
    source_types: dict[str, str], target_types: dict[str, dict[str, str]], coexist: bool
) -> list[Rule]:
    """dbt seed `config.column_types.<col>: <type>` has the same portability trap as
    contract `data_type:`, but the literal can appear in *either* direction: the
    source's probed literal, or a target's. No rule when every dialect agrees on every
    literal: nothing to fix, and a no-op ternary would only add noise.

    One rule for a column per line, one for `column_types: {a: int64, b: string}`."""
    # A seed column isn't cast by a macro: a float is a float, and `decimal` an exact number.
    if source_types.get("float64") == "decimal":
        source_types = {**source_types, "float64": "float64"}
        target_types = {
            d: {**types, "float64": exp.DataType.build("double", nullable=False).sql(d)} for d, types in target_types.items()
        }
    if "clickhouse" in target_types:  # an empty field of the file is NULL on the others, and '' or 0 there
        nullable = {name: f"Nullable({kind})" for name, kind in target_types["clickhouse"].items()}
        target_types = {**target_types, "clickhouse": nullable}
    abstract_by_literal: dict[str, str] = {}
    as_source: set[str] = set()  # the author's own words, kept as they are for the source
    for name, source_literal in _exclude_date_timestamp(source_types).items():
        literals = {source_literal, *(types[name] for types in target_types.values())}
        # ClickHouse has `String`, not `string`. The others don't mind the case.
        if len({literal if "clickhouse" in target_types else literal.lower() for literal in literals}) > 1:
            names = {name, "decimal"} if name == "numeric" else {name}
            as_source |= {n.lower() for n in names}
            for literal in literals | names:
                abstract_by_literal.setdefault(literal.lower(), name)
        elif name.lower() not in {literal.lower() for literal in literals}:
            # `int64`: every cast gives `bigint`, but a seed is created with the author's word, and only BigQuery has it.
            as_source.add(name.lower())
            abstract_by_literal.setdefault(name.lower(), name)
    if not abstract_by_literal:
        return []

    def _ternary(m: re.Match) -> str:
        written = m.group("type")
        name = abstract_by_literal[written.lower()]
        source_type = written if written.lower() in as_source else source_types[name]
        return _target_ternary(source_type, {d: types[name] for d, types in target_types.items()}, coexist)

    # Longest first: `numeric(28,6)` before `numeric`.
    types = "|".join(re.escape(k) for k in sorted(abstract_by_literal, key=len, reverse=True))
    in_braces = re.compile(rf"(?P<before>[{{,]\s*(?P<col>\w+):\s*)(?P<type>{types})(?=\s*[,}}])", re.IGNORECASE)

    def _inline(m: re.Match) -> str:
        return in_braces.sub(lambda c: c.group("before") + _quoted(_ternary(c)), m.group(0))

    def _quoted(value: str) -> str:
        return f'"{value}"' if "," in value and not value.startswith('"') else value  # `Decimal(28, 6)`

    return [
        RegexRule(
            pattern=re.compile(rf"^(?P<indent>[ \t]*)(?P<col>\w+):[ \t]*(?P<type>{types})[ \t]*$", re.IGNORECASE | re.MULTILINE),
            kind=lambda m: f"column_types.{m.group('col')}: {m.group('type').lower()}",
            describe=_ternary,
            replacement=lambda m: f"{m.group('indent')}{m.group('col')}: {_ternary(m)}",
            support=SUPPORT_TARGET_TERNARY,
        ),
        RegexRule(
            pattern=re.compile(r"\+?column_types:[ \t]*\{[^{}]*\}"),
            kind="column_types on one line",
            describe=_inline,
            replacement=_inline,
            support=SUPPORT_TARGET_TERNARY,
            applies=lambda m: _inline(m) != m.group(0),
        ),
    ]


# `seed_scraping__stations_brands`/`_recovered` have no `column_types` config at
# all, so DuckDB's CSV type inference picks INTEGER for `station_id` (fits the
# sampled values) while `int_scraping__station_brands_prep.yml`'s enforced
# contract declares BIGINT (INT64's cross-database mapping) — a contract
# failure on `target=duckdb` only. `build_seed_column_type_rule` above only
# *rewrites* an existing (already BigQuery- or target-literal) column_types
# entry; there is nothing to rewrite here, the config block itself is
# missing, so this inserts it fresh.
#
# NOT probed via type_map.json/CAST_TYPE_CANDIDATES like the rest of this
# module: those probe what a `cast(1 as {{ dbt.type_bigint() }})` *expression*
# compiles to (both render "bigint" — a CAST-context synonym BigQuery
# accepts). Seed `column_types` is a different context: dbt's seed materialization
# uses the literal directly as a raw catalog DDL column type, not through a
# cast. Verified by running `dbt seed --target dev` with `column_types:
# {station_id: bigint}`: BigQuery rejected it ("Invalid value for type: BIGINT
# is not a valid value") — its `CREATE TABLE` DDL requires the literal
# `INT64`, unlike a `CAST(... AS BIGINT)` expression. So this needs a real
# per-adapter ternary, using each adapter's actual DDL type keyword.
SEED_DDL_TYPE_LITERALS: dict[str, dict[str, str]] = {
    "int64": {"bigquery": "int64", "duckdb": "bigint"},
}

SEED_MISSING_COLUMN_TYPES: dict[str, dict[str, str]] = {
    "seed_scraping__stations_brands": {"station_id": "int64"},
    "seed_scraping__stations_brands_recovered": {"station_id": "int64"},
}


def build_seed_missing_column_types_rules(coexist: bool) -> list[Rule]:
    """BigQuery to DuckDB only: the literals below exist for no other dialect."""
    rules: list[Rule] = []
    for seed_name, columns in SEED_MISSING_COLUMN_TYPES.items():
        # (col, rendered ternary) pairs, computed once — kept apart from the
        # per-match indent so no further string-templating touches the
        # ternary's own literal `{{`/`}}` (a second `.format()`/f-string pass
        # over already-rendered `{{ ... }}` text would collapse it to `{ }`).
        col_ternaries = [
            (
                col,
                _target_ternary(
                    SEED_DDL_TYPE_LITERALS[abstract_type]["bigquery"],
                    {"duckdb": SEED_DDL_TYPE_LITERALS[abstract_type]["duckdb"]},
                    coexist,
                ),
            )
            for col, abstract_type in columns.items()
        ]

        def _replacement(m: re.Match, _cols: list[tuple[str, str]] = col_ternaries) -> str:
            indent = m.group("indent")
            body = "\n".join(f"{indent}      {col}: {ternary}" for col, ternary in _cols)
            return f"{m.group(0)}{indent}  config:\n{indent}    column_types:\n{body}\n"

        def _describe(m: re.Match, _cols: list[tuple[str, str]] = col_ternaries) -> str:
            return ", ".join(f"{col}: {t}" for col, t in _cols)

        rules.append(
            RegexRule(
                pattern=re.compile(
                    r"^(?P<indent>[ \t]*)- name: " + re.escape(seed_name) + r"$\n(?![ \t]*config:)",
                    re.MULTILINE,
                ),
                kind=f"{seed_name}: missing config.column_types",
                describe=_describe,
                replacement=_replacement,
                support=SUPPORT_TARGET_TERNARY,
            )
        )
    return rules


#: ClickHouse has no `database` in its profile: undefined there, and dbt refuses the project.
_TARGET_DATABASE = "target.database | default('')"


def build_undefined_database_rule() -> Rule:
    """For a ClickHouse target: the lines that this tool, or someone, wrote without a default."""
    return RegexRule(
        pattern=re.compile(r"^(?P<start>[ \t]*database:.*\btarget\.database)(?P<end>[ \t]*\}\}[\"']?[ \t]*)$", re.MULTILINE),
        kind=lambda m: "database: target.database",
        describe=lambda m: f"{{{{ {_TARGET_DATABASE} }}}}",
        replacement=lambda m: f"{m.group('start')} | default(''){m.group('end')}",
        support=SUPPORT_TARGET_TERNARY,
    )


def build_source_database_rule(source: str, coexist: bool) -> Rule:
    def _value(m: re.Match) -> str:
        if not coexist:
            return f"{{{{ {_TARGET_DATABASE} }}}}"
        return f"{{{{ '{m.group('db')}' if target.type == '{source}' else {_TARGET_DATABASE} }}}}"

    return RegexRule(
        # `sources: - name: ... database: <bigquery_project_id>` — a source-level
        # `database:` hardcoded to the BigQuery project id makes `source(...)`
        # resolve to a catalog that doesn't exist on any other adapter (confirmed:
        # `dbt run --target duckdb` on a model selecting this source raised
        # `Binder Error: Catalog "my-project" does not exist!`). No probing
        # needed — `target.database` is standard dbt Jinja context on every adapter
        # (resolves to the target's own configured database/catalog, e.g. the
        # DuckDB file's catalog name), so this is a static ternary like
        # SUPPORT_TARGET_TERNARY's contract data_type rewrite, not a probed literal.
        # Static, so the pattern is scoped to a bare identifier value (letters,
        # digits, underscore, hyphen — a valid BigQuery project id shape) with
        # nothing else on the line, so it can't accidentally match an
        # already-rewritten `database: "{{ ... }}"` line (starts with `"`, not an
        # identifier char) — naturally idempotent, no idempotent_marker needed.
        pattern=re.compile(r"^(?P<indent>[ \t]*)database:[ \t]*(?P<db>[A-Za-z_][\w-]*)[ \t]*$", re.MULTILINE),
        kind=lambda m: f"database: {m.group('db')}",
        describe=_value,
        replacement=lambda m: f'{m.group("indent")}database: "{_value(m)}"',
        support=SUPPORT_TARGET_TERNARY,
    )


def build_incremental_predicates_rule(coexist: bool) -> Rule:
    """For a DuckDB target. Only DuckDB: dropping the filter of a MERGE on a real
    warehouse would mean a full scan at every run."""

    def _value(m: re.Match) -> str:
        if not coexist:
            return "null"
        predicates = m.group("list").replace(chr(34), chr(92) + chr(34))
        return f"\"{{{{ none if target.type == 'duckdb' else {predicates} }}}}\""

    return RegexRule(
        # `config.incremental_predicates` is a list of raw SQL predicate strings
        # spliced verbatim into the MERGE statement — like contract `data_type`/seed
        # `column_types`, properties.yml can't use the dbt.* macro namespace here (no
        # model-compilation Jinja context, just plain yml rendering: confirmed by
        # `dbt run --target duckdb` raising "Compilation Error ... 'dbt' is
        # undefined" when a dbt.dateadd(...) call was tried in this position), so a
        # BigQuery-only date function (DATE_SUB/DATE_ADD/DATE_DIFF/...) has no
        # macro-only fix. The only proven-working escape hatch (already shipped in
        # agg_daily_fuel) is a `target.type == 'duckdb'` ternary that disables the
        # predicate entirely on DuckDB — merge runs unfiltered there instead, which
        # is fine for a single-file local target with no partition pruning to lose.
        pattern=re.compile(
            r"^(?P<indent>[ \t]*)incremental_predicates:[ \t]*"
            r"(?P<list>\[[^\n\]]*(?:date_(?:add|sub)|date_diff|datetime_diff|timestamp_diff)\([^\n\]]*\])"
            r"[ \t]*$",
            re.MULTILINE | re.IGNORECASE,
        ),
        kind="incremental_predicates (unguarded BigQuery-only function)",
        describe=_value,
        replacement=lambda m: f"{m.group('indent')}incremental_predicates: {_value(m)}",
        support=SUPPORT_TARGET_TERNARY,
    )


# `data_gouv.fuel_prices`/`fuel_prices_historic` are BigQuery-only external
# tables (no DuckDB-side table exists) — `dbt run --target duckdb` on any
# model selecting these fails with "Table with name ... does not exist!".
# `feat/duckdb-scaleway-local` already solved this once: dbt-duckdb's
# `config.external_location` lets a source resolve to an ad-hoc
# `read_parquet(...)` call instead of a catalog table, reading the same
# production data mirrored to Scaleway S3 (the `scw_fr_par` secret already
# configured in profiles.yml's `duckdb`/`local` targets). That branch's
# source file predates this one's structure, so only the `external_location`
# values are ported forward, anchored on each table's (verified unique in
# this repo) `error_after:` freshness line. `target.type == 'bigquery'`
# resolution (the source's `database:` config) is untouched — this only adds
# a DuckDB-only escape hatch, not a rewrite.
SOURCE_EXTERNAL_LOCATION_MAP: dict[str, str] = {
    r"error_after:[ \t]*\{count: 49, period: hour\}": (
        "read_parquet('s3://my-bucket/landing/prices/year=*/month=*/day=*/data.parquet', hive_partitioning=true)"
    ),
    r"error_after:[ \t]*\{count: 120, period: day\}": (
        "read_parquet('s3://my-bucket/landing/historic/prices.parquet')"
    ),
}


def build_source_external_location_rules(coexist: bool) -> list[Rule]:
    rules: list[Rule] = []
    for anchor_pattern, read_parquet_expr in SOURCE_EXTERNAL_LOCATION_MAP.items():
        ternary = f"\"{{{{ \\\"{read_parquet_expr}\\\" if target.type == 'duckdb' else none }}}}\""
        if not coexist:
            ternary = f'"{read_parquet_expr}"'

        def _replacement(m: re.Match, _ternary: str = ternary) -> str:
            # `error_after:` is a child of `freshness:`, one level deeper than
            # `external_location:` needs to be (a sibling of `freshness:`/
            # `loaded_at_field:` under `config:`) — drop one indent level
            # (2 spaces, this file's consistent indent unit) from the anchor.
            # Nested under `meta:`, not a direct `config:` key: dbt-core
            # flags any non-standard key placed straight under `config:` as
            # deprecated (`CustomKeyInConfigDeprecation`). dbt-duckdb reads
            # `external_location` from the same merged dict either way
            # (`SourceConfig.create_from_source` merges `source.meta` and
            # `source.config.extra`), so nesting under `meta:` is a pure
            # deprecation-silencing move with no behavior change — verified
            # by reading dbt-duckdb's own source (`utils.py`/`relation.py`),
            # not assumed.
            parent_indent = m.group("indent")[:-2]
            return f"{m.group(0)}{parent_indent}meta:\n{parent_indent}  external_location: {_ternary}\n"

        def _describe(m: re.Match, _t: str = ternary) -> str:
            return f"meta.external_location: {_t}"

        rules.append(
            RegexRule(
                pattern=re.compile(
                    r"^(?P<indent>[ \t]*)" + anchor_pattern + r"[ \t]*\n(?![ \t]*(?:external_location:|meta:))",
                    re.MULTILINE,
                ),
                kind="missing config.external_location",
                describe=_describe,
                replacement=_replacement,
                support=SUPPORT_TARGET_TERNARY,
            )
        )
    return rules


def build_jinja_rules(source: str, targets: list[str], coexist: bool) -> list[Rule]:
    """Repairs to dbt macro calls already present in .sql files."""
    rules: list[Rule] = []
    if "duckdb" in targets:
        rules.append(build_type_float_rule(coexist))
        rules.append(build_decimal_division_rule(coexist))
        rules.append(STALE_APPROX_QUANTILE_MEDIAN_RULE)
    return rules
