"""``sys._getframe`` walks the thread's active Python frames, natively.

Every compiled function, method and generator resume links a frame record
while it runs, and module bodies link a ``<module>`` record; the runtime
builds frame and code objects from those records. Before, ``sys._getframe``
reached host CPython, and strict no-libpython compilation replaced each
function that called it (PLY's ``get_caller_module_dict``) with a
NotImplementedError stub. The program runs under CPython and natively, and
the outputs must match.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python.pipeline import compile_python


_PROGRAM = textwrap.dedent(
    """
    import os
    import sys

    TOKEN = 42


    def describe(frame):
        code = frame.f_code
        return "%s %s %s %d" % (
            code.co_name, code.co_qualname,
            os.path.basename(code.co_filename), code.co_firstlineno,
        )


    def inner():
        here = sys._getframe()
        print("0", describe(here))
        print("1", describe(sys._getframe(1)))
        print("back", describe(here.f_back), describe(here.f_back.f_back))
        depth = 0
        frame = here
        last = here
        while frame is not None:
            depth += 1
            last = frame
            frame = frame.f_back
        print("depth", depth, describe(last))
        print("globals", last.f_globals is globals(), here.f_globals["TOKEN"])
        print("module locals", last.f_locals is last.f_globals)
        try:
            sys._getframe(depth)
        except ValueError as exc:
            print("ValueError", exc)
        print("negative", describe(sys._getframe(-3)))


    class Holder:
        def method(self):
            inner()


    def outer():
        Holder().method()


    def gen():
        yield describe(sys._getframe())
        yield describe(sys._getframe(1))


    outer()
    print("module", describe(sys._getframe()), sys._getframe().f_back)
    print("gen", list(gen()))
    """
)


# The function as a value of the module object, reached from a function that
# imports it.
_VALUE_PROGRAM = textwrap.dedent(
    """
    import types


    def name(frame):
        return frame.f_code.co_name


    def outer():
        import sys
        from sys import _getframe
        read = sys._getframe
        print(name(_getframe()), name(_getframe(1)), name(read(0)), name(read(-5)), name(sys._getframe(True)))
        for depth in ("x", 99):
            try:
                read(depth)
            except (TypeError, ValueError) as exc:
                print(type(exc).__name__, exc)


    outer()
    print(types.SimpleNamespace(a=1))
    """
)


@pytest.mark.parametrize("program", (_PROGRAM, _VALUE_PROGRAM), ids=("call", "value"))
def test_sys_getframe_matches_cpython(tmp_path, monkeypatch, pcc_runtime_archive, program):
    monkeypatch.setenv("PCC_RUNTIME_CC", "pcc")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    src = tmp_path / "frames.py"
    exe = tmp_path / "frames"
    src.write_text(program, encoding="utf-8")

    expected = subprocess.run(
        [sys.executable, str(src)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert run.stdout == expected.stdout
