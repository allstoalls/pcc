import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python_multi


def test_callable_positional_roots_ir(tmp_path):
    src = tmp_path / "main.py"
    src.write_text(
        "def invoke(fn, x):\n    return fn(x)\n"
        "def temporary(fn, x):\n    return fn([x])\n"
        "def eight(fn, x):\n    return fn(x, x, x, x, x, x, x, x)\n"
        "def nine(fn, x):\n    return fn(x, x, x, x, x, x, x, x, x)\n"
        "def unpack(fn, x):\n    return fn(x, **{})\n"
    )
    out = tmp_path / "main.ll"
    compile_python_multi([str(src)], str(out), emit_llvm_only=True,
                         entry_module="main", module_names=["main"])
    text = out.read_text()
    for name in ("invoke", "temporary", "eight", "nine", "unpack"):
        body = re.search(r"define[^\n]+@user_main_" + name + r"\([^\n]*\{(.*?)\n\}", text, re.S)
        assert body is not None
        # Borrow an eligible local first. A temporary still needs an owner.
        borrow = name in ("invoke", "eight")
        owned = name == "temporary"
        assert ("@py_obj_call_vector_borrowed_roots" in body[1]) == borrow
        assert ("@py_obj_call_value_roots" in body[1]) == owned
        assert ("@py_obj_call_slots" in body[1]) == (name == "nine")
        assert ("@py_obj_call_unpacked_roots" in body[1]) == (name == "unpack")


PROGRAM = """import gc
def f(x):
    return x + 7
def with_default(x, y=8):
    return x+y
def bad(x):
    raise ValueError("bad")
class C:
    def __call__(self, x):
        gc.collect()
        return x*2
    def m(self, x):
        return x-1
def invoke(fn,x):
    return fn(x)
def identity(x):
    gc.collect()
    return x
print(invoke(f, 2))
print(invoke(with_default, 2))
print(invoke(C(), 3))
print(invoke(C().m, 3))
print(invoke(lambda x: x+3, 3))
value = [1, 2]
print(invoke(identity, value) is value)
def temporary(fn, x):
    return fn([x])
def boundary(fn, x):
    return fn(x, x, x, x, x, x, x, x), fn(x, x, x, x, x, x, x, x, x)
def variadic(*args):
    gc.collect()
    return len(args), args[0] is args[-1]
print(temporary(identity, value)[0] is value, boundary(variadic, value))
try:
    invoke(bad, 1)
except ValueError as e:
    print(str(e))
try:
    invoke(42, 1)
except TypeError:
    print("not callable")
"""


@pytest.mark.integration
@pytest.mark.parametrize("arguments", ("x", "x, **{}"))
def test_callable_positional_roots_native(tmp_path, threaded_pcc_runtime_archive, arguments):
    src = tmp_path / "main.py"
    src.write_text(PROGRAM.replace("return fn(x)\n", "return fn(" + arguments + ")\n"))
    out = tmp_path / "native"
    compile_python_multi([str(src)], str(out), entry_module="main", module_names=["main"],
                         backend="self", ir_scaffold_mode="on",
                         runtime_archive=str(threaded_pcc_runtime_archive))
    expected = subprocess.run([sys.executable, str(src)], capture_output=True, timeout=120)
    actual = subprocess.run([str(out)], capture_output=True, timeout=120, env=dict(os.environ, PATH="/nonexistent"))
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, b"")
