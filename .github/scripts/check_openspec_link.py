"""Fails unless the PR description ($BODY) names an existing OpenSpec change:

    OpenSpec change: `rule-registry`

A trivial PR says why it has none: `OpenSpec change: none (typo)`.
"""

import os
import re
import sys
from pathlib import Path

CHANGES = Path("openspec/changes")


def check(body: str) -> str | None:
    """What is wrong, or None."""
    body = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
    line = re.search(r"^OpenSpec change:[ \t]*(.*)$", body, re.MULTILINE | re.IGNORECASE)
    if line is None or not line[1].strip():
        return "The description needs a line `OpenSpec change: <change name>`."
    value = line[1].strip()
    if re.match(r"none\b", value, re.IGNORECASE):
        return None if re.search(r"\(\s*\w[^)]*\)", value) else "Say why: `OpenSpec change: none (reason)`."
    name = re.match(r"`?([\w-]+)`?", value)
    # Archived changes are renamed `YYYY-MM-DD-<name>`.
    known = {re.sub(r"^\d{4}-\d{2}-\d{2}-", "", p.name) for p in [*CHANGES.glob("*"), *CHANGES.glob("archive/*")]}
    if name is None or name[1] not in known - {"archive"}:
        return f"No such change in {CHANGES}: {value}"
    return None


if __name__ == "__main__":
    problem = check(os.environ.get("BODY", ""))
    if problem:
        sys.exit(problem)
    print("Linked OpenSpec change found.")
