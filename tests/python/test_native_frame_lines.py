"""``frame.f_lineno``: the line each running frame is at.

A compiled activation stores its line in its frame record before a call that
can run Python code (pcc.ir.ir._publish_frame_line), and ``sys._getframe``
reads it.
"""

import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

PROGRAM = Path(__file__).with_name("frame_lines_program.py")


@pytest.mark.integration
def test_frame_lines_match_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text(PROGRAM.read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, expected.stderr)


def _line_stores(source: str) -> dict[str, list[str]]:
    """The lines each function of ``source`` stores, in emission order."""
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift

    module = type_infer.infer_module(parse_and_lift(textwrap.dedent(source), "lines.py", "lines"))
    text = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    found = {}
    for name, body in re.findall(r"^define [^@]*@([\w.]+)\([^{]*\{\n(.*?)^\}", text, re.M | re.S):
        found[name] = re.findall(r"store i64 (\d+), ptr %activation\.frame\.", body)
    return found


def test_only_calls_that_can_run_python_store_a_line():
    stores = _line_stores(
        """
        from pcc import i64

        def quiet(limit: i64) -> i64:
            total: i64 = 0
            index: i64 = 0
            while index < limit:
                total += index * 2
                index += 1
            return total

        def one(action):
            action()

        def two(action):
            number = 1
            action(number); action(number + 1)
            action()
        """
    )
    # The loop's own store is for a signal handler, on the poll's slow path.
    assert set(stores["user_lines_quiet"]) <= {"7"}
    assert set(stores["user_lines_one"]) == {"13"}
    assert set(stores["user_lines_two"]) == {"17", "18"}
