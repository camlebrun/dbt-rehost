"""Quote- and paren-aware splitting."""

from __future__ import annotations


def _split_top_level_args(arg_text: str) -> list[str]:
    """Split a function-call argument string on top-level commas only."""
    args: list[str] = []
    depth = 0
    in_string: str | None = None
    current: list[str] = []
    i = 0
    while i < len(arg_text):
        ch = arg_text[i]
        if in_string:
            current.append(ch)
            if ch == "\\" and i + 1 < len(arg_text):
                i += 1
                current.append(arg_text[i])
            elif ch == in_string:
                in_string = None
        elif ch in ("'", '"'):
            in_string = ch
            current.append(ch)
        elif ch in "([{":
            depth += 1
            current.append(ch)
        elif ch in ")]}":
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            args.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
        i += 1
    tail = "".join(current).strip()
    if tail:
        args.append(tail)
    return args
