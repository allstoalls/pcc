"""CPython 3.15 bisect key projection, insertion, sequence and bounds contracts."""
import os
import subprocess
import sys

from pcc.driver.cli_core import cli_main


PROGRAM = """
import bisect

class Bound:
    def __index__(self):
        return 1

class LargeBound:
    def __index__(self):
        return 2**88

class Rows:
    def __init__(self, rows):
        self.rows = rows
    def __len__(self):
        return len(self.rows)
    def __getitem__(self, n):
        return self.rows[n]
    def insert(self, at, item):
        print("insert", at, item[1])
        self.rows.insert(at, item)

def score(row):
    print("key", row[1])
    return row[0]

def main():
    values = [(1, "a"), (2, "b"), (2, "c"), (4, "d")]
    print(bisect.bisect_left(values, 2, key=score))
    print(bisect.bisect(values, 2, lo=Bound(), key=score))
    new = (2, "before")
    bisect.insort_left(values, new, key=score)
    print(values[1] is new)
    rows = Rows(values)
    last = (2, "after")
    bisect.insort(rows, last, key=score)
    print(rows[4] is last, values)
    print(bisect.bisect_right([1,2,3], 2, hi=-1), bisect.bisect_left([1,3], 2, hi=Bound()))
    print(bisect.bisect_left([1,3], 2, 1, 0), bisect.bisect([1,3], 2, hi=-2))
    for low in (-1, 0.5, 2**88):
        try:
            bisect.bisect_left(values, 2, low, key=score)
        except (ValueError, TypeError, OverflowError) as exc:
            print(type(exc).__name__, str(exc))
    for high in (0.5, 2**88, LargeBound()):
        try:
            bisect.bisect(values, 2, hi=high, key=score)
        except (TypeError, OverflowError) as exc:
            print(type(exc).__name__, str(exc))
    try:
        bisect.insort_left(values, new, lo=-1, key=score)
    except ValueError as exc:
        print(str(exc), len(values))
    for bad in ({}, set()):
        try:
            bisect.bisect(bad, 3)
        except TypeError as exc:
            print(str(exc))
    try:
        bisect.insort(values, 9, key=score)
    except TypeError:
        print("unchanged", len(values))

main()
"""


def test_bisect_and_insort_match_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    src = tmp_path / "search.py"
    src.write_text(PROGRAM)
    exe = tmp_path / ("search.exe" if os.name == "nt" else "search")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    ref = subprocess.run([sys.executable, "-I", str(src)], capture_output=True, check=True, timeout=20)
    assert cli_main([str(src), "-o", str(exe)]) == 0
    got = subprocess.run([str(exe)], capture_output=True, timeout=20)
    assert (got.returncode, got.stderr) == (0, b"")
    assert got.stdout == ref.stdout
