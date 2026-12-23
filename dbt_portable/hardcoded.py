"""Hand-written rewrites: the last resort, when no dbt macro exists and sqlglot gets
it wrong. Indexed by target dialect, never by pair.

Every entry needs the evidence that it returns the right VALUE, from a real
`dbt show`/`dbt run`. No evidence, no entry: the finding is then only reported.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlglot import exp


@dataclass(frozen=True)
class Hardcoded:
    #: The expression in the target dialect, or None if this shape isn't covered.
    render: Callable[[exp.Expr], str | None]
    evidence: str

    def __post_init__(self) -> None:
        if not self.evidence.strip():
            raise ValueError("A hand-written rewrite needs evidence from a real execution")


def _duckdb_quantile(node: exp.Expr) -> str | None:
    """`APPROX_QUANTILES(x, n)[OFFSET(k)]` is the k/n quantile."""
    quantiles = node.this
    if not isinstance(quantiles, exp.ApproxQuantiles) or len(node.expressions) != 1 or node.args.get("offset") != 0:
        return None
    n, k = quantiles.expression, node.expressions[0]
    if not (isinstance(n, exp.Literal) and isinstance(k, exp.Literal)) or isinstance(quantiles.this, exp.Distinct):
        return None
    return f"quantile_cont({quantiles.this.sql('duckdb')}, {int(k.this) / int(n.this)})"


HARDCODED: dict[str, dict[type[exp.Expr], Hardcoded]] = {
    "duckdb": {
        exp.Bracket: Hardcoded(
            render=_duckdb_quantile,
            evidence=(
                "dbt show on dbt-duckdb 1.12.0, DECIMAL(18,3) values 1.200, 1.879, 1.879, 9.500: "
                "quantile_cont(x, 0.5) = 1.879 and quantile_cont(x, 0.9) = 7.213, both DECIMAL(18,3). "
                "It is exact, where approx_quantile interpolates differently and returned 9.5 for 0.9."
            ),
        ),
    },
}


def hardcoded(node: exp.Expr | None, target: str) -> str | None:
    entry = HARDCODED.get(target, {}).get(type(node)) if node is not None else None
    return entry.render(node) if entry and node is not None else None
