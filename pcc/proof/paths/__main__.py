"""Command line of the path theory.

``python -m pcc.proof.paths check FILE...`` checks files.
``python -m pcc.proof.paths show FILE NAME...`` also computes definitions
without parameters and prints their values.
"""

from __future__ import annotations

import sys

from .source import Session, SourceError

USAGE = """\
usage: python -m pcc.proof.paths check FILE [FILE ...]
       python -m pcc.proof.paths show FILE NAME [NAME ...]"""


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2 or argv[0] not in ("check", "show"):
        print(USAGE, file=sys.stderr)
        return 2
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 100000))
    session = Session()
    files = argv[1:] if argv[0] == "check" else argv[1:2]
    try:
        for path in files:
            module = session.check_file(path)
        for name in argv[2:] if argv[0] == "show" else ():
            print(f"{name} = {session.normal_form(module.name, name)}")
    except (SourceError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    except KeyError as error:
        print(f"{files[0]} has no definition {error.args[0]} without parameters", file=sys.stderr)
        return 1
    print(f"checked {len(files)} file{'s' * (len(files) != 1)}: {len(session.kernel.order)} declarations")
    return 0


if __name__ == "__main__":
    sys.exit(main())
