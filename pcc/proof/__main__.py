"""Command line of the proof checker.

``python -m pcc.proof check PATH...`` checks Python files.
``python -m pcc.proof export CERTIFICATE PATH...`` checks them and writes
everything accepted to a file that ``python -m pcc.proof.recheck`` reads.
"""

from __future__ import annotations

import os
import sys

from pcc.proof.certificate import certificate_lines
from pcc.proof.session import CheckError, Session

USAGE = """\
usage: python -m pcc.proof check PATH [PATH ...]
       python -m pcc.proof export CERTIFICATE PATH [PATH ...]"""


def _python_files(path):
    if os.path.isdir(path):
        found = []
        for directory, names, files in os.walk(path):
            names[:] = sorted(name for name in names if name != "__pycache__")
            for name in sorted(files):
                if name.endswith(".py"):
                    found.append(os.path.join(directory, name))
        return found
    return [path]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv else ""
    first_path = {"check": 1, "export": 2}.get(command)
    if first_path is None or len(argv) <= first_path:
        print(USAGE, file=sys.stderr)
        return 2
    if command == "export" and argv[1].endswith(".py"):
        print(f"{argv[1]} is a Python file, not a place for the certificate", file=sys.stderr)
        return 2
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 100000))
    session = Session()
    try:
        for argument in argv[first_path:]:
            for path in _python_files(argument):
                session.check_file(path)
    except CheckError as error:
        print(str(error), file=sys.stderr)
        return 1
    if command == "export":
        try:
            with open(argv[1], "w", encoding="utf-8") as handle:
                for line in certificate_lines(session.kernel):
                    handle.write(line + "\n")
        except OSError as error:
            print(f"{argv[1]}: cannot write: {os.strerror(error.errno)}", file=sys.stderr)
            return 1
    total = 0
    for module in sorted(session.reports):
        _, names = session.reports[module]
        total += len(names)
        print(f"{module}: {len(names)} declarations")
    print(f"checked {total} declarations in {len(session.reports)} modules")
    return 0


if __name__ == "__main__":
    sys.exit(main())
