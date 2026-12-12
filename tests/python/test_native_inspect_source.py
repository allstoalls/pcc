"""The inspect provider's module, file, source and frame queries, natively.

PLY's lex and yacc validators call inspect.getmodule, getsourcefile and
getsourcelines on the grammar module, and pcc.value_model walks
inspect.currentframe(). These reached host CPython before inspect had a
compiled provider, so strict no-libpython compilation replaced each calling
function with a NotImplementedError stub. The program runs under CPython
and natively, and the outputs must match.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

from pcc.frontends.python.pipeline import compile_python


_HELPER = textwrap.dedent(
    """
    def p_rule(p):
        "rule : WORD"


    class Rules:
        def p_method(self, p):
            "rule : WORD"
    """
)

_PROGRAM = textwrap.dedent(
    """
    import inspect
    import os

    import inspect_helper


    def show_error(callable_, value):
        try:
            callable_(value)
        except (TypeError, OSError) as exc:
            print(type(exc).__name__, exc)


    print("getmodule function", inspect.getmodule(inspect_helper.p_rule) is inspect_helper)
    print("getmodule method", inspect.getmodule(inspect_helper.Rules().p_method) is inspect_helper)
    print("getmodule class", inspect.getmodule(inspect_helper.Rules) is inspect_helper)
    print("getmodule module", inspect.getmodule(inspect_helper) is inspect_helper)
    source_file = inspect.getsourcefile(inspect_helper)
    print("getsourcefile", os.path.basename(source_file), source_file == inspect_helper.__file__)
    print("getfile function", os.path.basename(inspect.getfile(inspect_helper.p_rule)))
    print("getfile class", os.path.basename(inspect.getfile(inspect_helper.Rules)))
    # ply.yacc reads these from p_ rules and from a bound p_error.
    method = inspect_helper.Rules().p_method
    print("bound method", method.__func__ is inspect_helper.Rules.p_method,
          method.__qualname__, method.__module__)
    for rule in (inspect_helper.p_rule, method):
        code = rule.__code__
        print("code", code.co_name, code.co_qualname, code.co_firstlineno,
              os.path.basename(code.co_filename), code.co_argcount)
    lines, start = inspect.getsourcelines(inspect_helper)
    print("getsourcelines", start, len(lines), repr(lines[1]), lines[-1].endswith("\\n"))
    print("getsource", inspect.getsource(inspect_helper) == "".join(lines))
    print("ismodule", inspect.ismodule(inspect_helper), inspect.ismodule(inspect_helper.Rules))
    show_error(inspect.getfile, 42)
    show_error(inspect.getsourcelines, 42)


    def caller():
        frame = inspect.currentframe()
        return frame.f_code.co_name, frame.f_back.f_code.co_name


    print("currentframe", caller(), inspect.currentframe().f_code.co_name)
    """
)


def test_inspect_source_queries_match_cpython(tmp_path, monkeypatch, pcc_runtime_archive):
    monkeypatch.setenv("PCC_RUNTIME_CC", "pcc")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    src = tmp_path / "inspect_source.py"
    exe = tmp_path / "inspect_source"
    src.write_text(_PROGRAM, encoding="utf-8")
    (tmp_path / "inspect_helper.py").write_text(_HELPER, encoding="utf-8")

    expected = subprocess.run(
        [sys.executable, "-B", str(src)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert run.stdout == expected.stdout
