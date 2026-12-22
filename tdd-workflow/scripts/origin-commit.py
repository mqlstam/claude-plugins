#!/usr/bin/env python3
"""The commit a branch of origin is at now, fetched by its id, so that no ref every checkout
of this clone shares moves (`origin_tip.py` says why).

    origin-commit.py [<branch>]        origin's <branch> (its default branch when none is
                                       named): print the commit it is at, fetched by id
    origin-commit.py --commit <id>...  fetch each full commit id this clone lacks, by id,
                                       and print it

Exit 0 with the id on stdout; 1 when origin holds no such branch, or names a commit the fetch
did not bring; 2 when git could not ask origin or fetch (its message on stderr), or on usage.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import origin_tip  # noqa: E402


def main(argv: list[str]) -> int:
    args = argv[1:]
    if args[:1] == ["--commit"]:
        oids = args[1:]
        if not oids or not all(origin_tip.OID.match(oid) for oid in oids):
            print("refused: --commit takes one or more full commit ids", file=sys.stderr)
            return 2
        why, git_failed = origin_tip.fetch_by_id(oids)
        if why is not None:
            print(f"refused: {why}", file=sys.stderr)
            return 2 if git_failed else 1
        print("\n".join(oids))
        return 0
    if len(args) > 1 or (args and args[0].startswith("-")):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    tip, branch, why, git_failed = origin_tip.current(args[0] if args else None)
    if tip is None:
        print(f"refused: {why}", file=sys.stderr)
        return 2 if git_failed else 1
    print(tip)
    print(f"origin's {branch} is at {tip}, fetched by its id; no ref moved", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
