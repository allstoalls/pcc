"""Active native Python calls enforce limits and leave on every exit."""

import os
import subprocess

import pytest


PROGRAM = '''
from sys import getrecursionlimit
from pcc.extern import extern, c_int64
set_limit = extern("py_sys_setrecursionlimit", (c_int64,), c_int64)
depth = extern("py_recursion_depth", (), c_int64)

class Item:
    def __init__(self, value) -> None:
        self.value = value

def recurse(count):
    if count == 0:
        return 0
    return recurse(count - 1) + 1

def values():
    yield depth()
    yield depth()

def run():
    assert getrecursionlimit() == 1000
    index = 0
    while index < 32:
        value = Item(index)
        assert value.value == index
        index += 1
    assert depth() == 1
    iterator = values()
    assert depth() == 1
    assert next(iterator) == 2
    assert depth() == 1
    assert next(iterator) == 2
    assert depth() == 1
    assert set_limit(16) == 1
    try:
        recurse(100)
    except RecursionError:
        pass
    else:
        raise AssertionError("missing RecursionError")
    assert depth() == 1
    assert set_limit(1000) == 1
    assert recurse(8) == 8

run()
assert depth() == 0
print("RECURSION_OK")
'''


def test_from_sys_recursion_limit_reaches_owned_emitter(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "recursion_alias.py"
    source.write_text("from sys import getrecursionlimit as limit\n"
                      "def read_limit():\n    return limit()\n"
                      "print(read_limit())\n")
    output = tmp_path / "recursion_alias.ll"
    compile_python(str(source), str(output), emit_llvm_only=True,
                   backend="self", ir_scaffold_mode="on", target_triple="arm64-apple-darwin")
    ir_text = output.read_text()
    calls = [line for line in ir_text.splitlines() if "call " in line]
    assert any("call i64" in line and "@py_sys_getrecursionlimit(" in line for line in calls)
    assert not any("@py_cpy_import(" in line for line in calls)
    assert emit_owned_object(ir_text, "arm64-apple-darwin")[:4] == b"\xcf\xfa\xed\xfe"


def test_only_the_listed_functions_count():
    """``__pcc_recursion_counts__`` lists the functions of a library module that count."""
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    source = ("__pcc_recursion_counts__ = ('outer', 'method')\n"
              "def outer(n):\n    return helper(n)\n"
              "def helper(n):\n    return n and outer(n - 1)\n"
              "class Reader:\n"
              "    def method(self, n):\n        return self.other(n)\n"
              "    def other(self, n):\n        return n and self.method(n - 1)\n"
              "def around():\n    def outer(n):\n        return n\n    return outer\n")
    typed = infer_module(parse_and_lift(source, "counts.py", "counts"))
    text = str(L1CodeGen(typed, ir_scaffold_mode="on").generate(typed))
    parts = text.split("\ndefine ")[1:]
    counted = [part.partition("(")[0] for part in parts if "@py_recursion_enter(" in part]
    assert len(counted) == 3 and all("outer" in name or "method" in name for name in counted), counted
    # Like C code, the functions have no frames and are in no traceback.
    for part in parts:
        if "@py_recursion_enter(" in part:
            assert "@py_recursion_enter(ptr null, ptr null)" in part, part
        if "_status_report" not in part.partition("(")[0]:
            assert "@py_exc_append_current_frame(" not in part and "@py_exc_append_frame_carets(" not in part, part
    assert len([line for line in text.splitlines() if " call " in line and "@py_frame_push(" in line]) == 1


@pytest.mark.integration
def test_native_recursion_unwinds_methods_generators_and_errors(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    source = tmp_path / "recursion.py"
    source.write_text(PROGRAM)
    output = tmp_path / "native"
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        result = subprocess.run([str(output)], timeout=30, capture_output=True, text=True,
                                env=dict(os.environ, PCC_GC_BACKEND=str(backend)))
        assert result.returncode == 0, result.stdout + result.stderr
        assert result.stdout == "RECURSION_OK\n"
