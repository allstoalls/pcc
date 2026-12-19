"""Slicing a field that starts as None, and slicing what has no sequence.

Cython's scanner sets ``self.put_back_on_failure = None`` in ``__init__``,
and ``tentatively_scan`` assigns a list to it through another name before
reading ``reversed(scanner.put_back_on_failure[:-1])``. pcc typed the field
NoneType from the constructor alone and refused the slice with "Layer 1 slice
on type NoneType not supported", although it subscripts, calls and narrows
the same field by its value at run time. A slice of anything but a built-in
sequence is now the subscript ``obj[slice(lo, hi, step)]``, as in CPython: a
real None raises TypeError and a dict looks the slice up. The program prints
the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

_PROGRAM = '''
    class Scanner:
        def __init__(self):
            self.put_back_on_failure = None
            self.log = []

        def put_back(self, sy, text):
            self.log.append((sy, text))


    def tentatively_scan(scanner: Scanner, failed: bool):
        outer = scanner.put_back_on_failure
        scanner.put_back_on_failure = []
        scanner.put_back_on_failure.extend([("a", "1"), ("b", "2"), ("c", "3")])
        if failed:
            for put_back in reversed(scanner.put_back_on_failure[:-1]):
                scanner.put_back(*put_back)
        scanner.put_back_on_failure[1:] = [("z", "9")]
        kept = scanner.put_back_on_failure[:]
        scanner.put_back_on_failure = outer
        return kept


    def nested_scan(scanner: Scanner):
        outer = scanner.put_back_on_failure
        scanner.put_back_on_failure = []
        try:
            yield scanner.put_back_on_failure
        finally:
            if outer is not None:
                outer.extend(scanner.put_back_on_failure)
            scanner.put_back_on_failure = outer


    def suspended_argument(scanner: Scanner):
        outer = scanner.put_back_on_failure
        outer.extend((yield "ready"))


    def slice_of(value):
        try:
            return value[1:2]
        except (TypeError, KeyError) as exc:
            return type(exc).__name__ + ": " + str(exc)


    def store_into(value):
        try:
            value[1:2] = [0]
            return value
        except TypeError as exc:
            return "TypeError: " + str(exc)


    scanner = Scanner()
    print(tentatively_scan(scanner, True), scanner.log, scanner.put_back_on_failure)
    parent = nested_scan(scanner)
    rows = next(parent)
    child = nested_scan(scanner)
    next(child).append("child")
    next(child, None)
    assert scanner.put_back_on_failure is rows
    waiting = suspended_argument(scanner)
    print(next(waiting))
    scanner.put_back_on_failure = []
    try:
        waiting.send(["saved"])
    except StopIteration:
        pass
    print(rows, scanner.put_back_on_failure)
    next(parent, None)
    try:
        next(suspended_argument(scanner))
    except AttributeError as error:
        print("missing", error)
    try:
        scanner.put_back_on_failure[:1]
    except TypeError as exc:
        print("TypeError:", exc)
    for value in (None, 7, {"a": 1}, {slice(1, 2): "hit"}, [1, 2, 3], "xyz"):
        print(slice_of(value), store_into(value))
'''


def test_slices_of_none_started_fields_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "main.py"
    main.write_text(textwrap.dedent(_PROGRAM).lstrip(), encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-E", "-s", str(main)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    binary = tmp_path / "main.out"
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout
