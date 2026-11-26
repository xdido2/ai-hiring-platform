#!/usr/bin/env python3
"""Regenerates the Mermaid ER blocks in erd.md from schema.dbml.

schema.dbml is the single source of truth for tables, columns and
relationships. The Mermaid here is a *relationship map only* - deliberately no
column lists, because duplicating 17 tables of field definitions into a second
file is exactly how the two drift apart. Columns and types live in schema.dbml
and nowhere else.

One diagram per TableGroup. A relationship is drawn when either end is in the
group, so a table pulled in from another group shows up as context.

Usage:  python3 tools/export-erd.py        (from anywhere)
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DBML = ROOT / "schema.dbml"
TARGET = ROOT / "erd.md"


def parse(dbml: str):
    """Returns (groups, refs, not_null) from a DBML source."""
    groups: dict[str, list[str]] = {}
    for m in re.finditer(r"^TableGroup (\w+)[^{]*\{([^}]*)\}", dbml, re.MULTILINE):
        groups[m.group(1)] = m.group(2).split()

    refs = []
    for m in re.finditer(
        r"^Ref: (\w+)\.(\w+) > (\w+)\.(\w+)(.*)$", dbml, re.MULTILINE
    ):
        child, col, parent, _, rest = m.groups()
        refs.append((child, col, parent, "cascade" in rest))

    not_null: set[tuple[str, str]] = set()
    for tm in re.finditer(r"^Table (\w+) \{(.*?)^\}", dbml, re.MULTILINE | re.DOTALL):
        table, body = tm.group(1), tm.group(2)
        for line in body.splitlines():
            cm = re.match(r"\s+(\w+) [\w\"().]+\s*\[(.*)\]", line)
            if cm and "not null" in cm.group(2):
                not_null.add((table, cm.group(1)))
    return groups, refs, not_null


def diagram(tables: list[str], refs, not_null) -> str:
    members = set(tables)
    lines = ["erDiagram"]
    seen = set()
    for child, col, parent, cascade in refs:
        if child not in members and parent not in members:
            continue
        # "||--|{" when the foreign key is mandatory, "||--o{" when optional.
        card = "||--|{" if (child, col) in not_null else "||--o{"
        label = col + (", cascade" if cascade else "")
        line = f"    {parent} {card} {child} : \"{label}\""
        if line not in seen:
            seen.add(line)
            lines.append(line)
    return "\n".join(lines)


def main() -> int:
    if not DBML.exists():
        print(f"missing {DBML}", file=sys.stderr)
        return 1
    groups, refs, not_null = parse(DBML.read_text())
    if not groups:
        print("no TableGroup found in schema.dbml", file=sys.stderr)
        return 1

    text = TARGET.read_text()
    for name, tables in groups.items():
        begin, end = f"<!-- BEGIN GENERATED: {name} -->", f"<!-- END GENERATED: {name} -->"
        pattern = re.compile(re.escape(begin) + r".*?" + re.escape(end), re.DOTALL)
        if not pattern.search(text):
            print(f"marker pair for {name} not found in {TARGET.name}", file=sys.stderr)
            return 1
        block = f"{begin}\n\n```mermaid\n{diagram(tables, refs, not_null)}\n```\n\n{end}"
        text = pattern.sub(lambda _: block, text)
        print(f"generated {name} ({len(tables)} tables)")

    TARGET.write_text(text)
    print(f"updated {TARGET.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
