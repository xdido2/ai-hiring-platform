#!/usr/bin/env python3
"""Fails if any column in schema.dbml has no note.

Every column carries a note saying what it holds and which part of the backend
writes or reads it. The notes compile into COMMENT ON COLUMN statements, so
they reach the database itself - a column with no note is a column nobody can
explain from psql.
"""
from __future__ import annotations

import pathlib
import re
import sys

DBML = pathlib.Path(__file__).resolve().parent.parent / "schema.dbml"


def main() -> int:
    text = DBML.read_text()
    total = 0
    missing: list[str] = []

    for tm in re.finditer(r"^Table (\w+) \{(.*?)^\}", text, re.MULTILINE | re.DOTALL):
        table, body = tm.group(1), tm.group(2)
        # Drop nested blocks so index and Note lines are not read as columns.
        body = re.sub(r"^\s+indexes \{.*?^\s+\}", "", body, flags=re.MULTILINE | re.DOTALL)
        body = re.sub(r"^\s+Note: '''.*?'''", "", body, flags=re.MULTILINE | re.DOTALL)

        for line in body.splitlines():
            m = re.match(r'\s+(\w+) ("?[\w(),]+"?)\s*(\[.*\])?\s*$', line)
            if not m:
                continue
            total += 1
            if not m.group(3) or "note:" not in m.group(3):
                missing.append(f"{table}.{m.group(1)}")

    if missing:
        print(f"{len(missing)} of {total} columns have no note:", file=sys.stderr)
        for name in missing:
            print(f"  {name}", file=sys.stderr)
        return 1
    print(f"all {total} columns carry a note")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
