"""Caller namespaces for direct eval and exec (built-in functions, PEP 667)."""

import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
from tests.python.test_shared_call_binding import _emit, _function


PROGRAM = '''import gc
global_value = 19
scope_result = eval("global_value * 2")
print(scope_result)
exec("added_in_module = global_value + 1")
print(eval("added_in_module"))

class Holder:
    def compute(self, n):
        return eval("n + self.value")

def run(n, flag):
    token = object()
    if flag:
        maybe = token
    print(eval("n + global_value"), eval("token") is token)
    print(eval("'maybe' in locals()"))
    initial = n
    exec("n = 100")
    print(n == initial, eval("n") == n)
    try:
        eval("missing_name")
    except NameError:
        print("missing")
    before = locals()
    print(eval((saved := "saved")) is saved)
    print("saved" not in before, locals()["saved"] is saved)
    gc.collect()
    print(eval("token") is token)

def shadow(eval, exec):
    return eval("ignored"), exec("again")

def hidden(globals, locals):
    return eval("globals + locals", None, None)

run(2, True)
run(5, False)
obj = Holder()
obj.value = 6
print(obj.compute(4))
print(shadow(lambda source: 3, lambda source: 8), hidden(13, 17))
print(eval("7 * 9", {}))
print(eval("-" + "9" * 32) == -(10**32 - 1))
'''


def test_implicit_eval_builds_caller_namespaces_only_where_needed():
    direct = _function(_emit("def probe(x):\n    return eval('x')\n"))
    assert "locals.dict" in direct and "globals.dict" in direct
    assert "strict.nolib.stub" not in direct
    nested = _function(_emit("def probe():\n    before = locals()\n    return eval((saved := 'saved'))\n"))
    assert "locals.dict" in nested and "globals.dict" in nested
    assert "strict.nolib.stub" not in nested
    for source in ("def probe(eval):\n    return eval('x')\n",
                   "def probe(x):\n    return eval('x', {'x': x})\n",
                   "def probe(source):\n    return eval(*source)\n",
                   "def probe():\n    return eval()\n",
                   "def probe(x):\n    return abs(x)\n"):
        body = _function(_emit(source))
        assert "locals.dict" not in body and "globals.dict" not in body


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_implicit_eval_exec_match_cpython(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    reference = subprocess.run([sys.executable, "-I", "-c", PROGRAM], timeout=15,
                               text=True, capture_output=True, check=True)
    assert reference.stderr == ""
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, reference.stdout, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe="2")
