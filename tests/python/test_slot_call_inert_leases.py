"""Slot calls on the one collector match CPython.

Address leases are removed with the relocating collectors (item 2 (d)): the
lease-word and collector-selection cases of this file were deleted. The
attribute and method call program still runs against CPython.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

PROGRAM = textwrap.dedent("""
    class Point:
        def __init__(self, x: int, y: int) -> None:
            self.x = x
            self.y = y

        def total(self) -> int:
            return self.x + self.y

        def scaled(self, factor: int) -> "Point":
            return Point(self.x * factor, self.y * factor)


    def main() -> None:
        point = Point(1, 2)
        total = 0
        index = 0
        while index < 2000:
            total += point.total()
            other = point.scaled(index % 7)
            total += other.x - other.y
            index += 1
        names = [str(index) for index in range(50)]
        print(total, len(names), names[-1].zfill(4), "-".join(names[:5]))


    if __name__ == "__main__":
        main()
    """).lstrip()


def test_attribute_and_method_calls_match_cpython_on_every_collector(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "leases.py"
    executable = tmp_path / "leases.out"
    source.write_text(PROGRAM, encoding="utf-8")
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=30)
    assert reference.returncode == 0, reference.stderr
    for backend in (0,):
        result = subprocess.run([str(executable)], capture_output=True, text=True,
                                timeout=60, env=dict(os.environ, PCC_GC_BACKEND=str(backend)))
        assert result.returncode == 0, (backend, result.stderr)
        assert result.stdout == reference.stdout, backend
