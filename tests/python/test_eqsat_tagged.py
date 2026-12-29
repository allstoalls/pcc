"""Truth tests must preserve Python's binary and truth protocols.

https://docs.python.org/3.15/reference/datamodel.html#emulating-numeric-types
https://docs.python.org/3.15/reference/datamodel.html#object.__bool__
"""

from pathlib import Path
import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.ir.eqsat import tagged
from tests.owned_ir_validation import verify_ir_text
from tests.python.test_shared_call_binding import _emit, _function


def test_mask_fast_edge_tests_the_tag_and_never_materializes_a_result(monkeypatch):
    source = "def probe(value):\n    if value & 5:\n        return 1\n    return 0\n"
    text = _emit(source)
    verify_ir_text(text)
    body = _function(text)
    assert re.search(r"mask\.tag\S* = and i64 [^,]+, 1\b", body)
    fast = re.search(r"^mask\.tagged[^:]*:(.*?br i1[^\n]*)", body, re.M | re.S)
    assert fast is not None and re.search(r"and i64 [^,]+, 10\b", fast[1])
    assert "call " not in fast[1] and "inttoptr " not in fast[1]
    assert "@py_obj_and(" in body and "@py_obj_truthy(" in body
    monkeypatch.setattr(tagged, "_search", lambda mask: mask * 2 + 1)
    assert "mask.tagged" not in _function(_emit(source))


def test_builtin_alias_benchmark_reaches_the_rule():
    source = Path("benchmarks/python/features/operations.py").read_text()
    body = _function(_emit(source[source.index("def builtin_alias"):source.index("def format_members")]),
                     "user_binding_builtin_alias")
    assert "mask.tagged" in body and "mask.bits" in body


@pytest.mark.parametrize("test", ["value & (1 << 62)", "value & mask", "external & 1", "1 & value"])
def test_unsupported_operands_stay_on_their_original_route(test):
    source = f"external = 1\ndef probe(value, mask):\n    if {test}:\n        return 1\n    return 0\n"
    assert "mask.tagged" not in _function(_emit(source))


PROGRAM = """
events = []

class Answer:
    def __bool__(self):
        events.append("truth")
        return False

class Value:
    def __and__(self, other):
        events.append(other)
        return Answer()

class Sub(int):
    def __and__(self, other):
        raise RuntimeError("custom")

def probe(value):
    if value & 5:
        return "on"
    return "off"

def more(x):
    if x & 1 or x & 2:
        return True
    return False

def loop(x):
    while x & 1:
        x -= 1
    return x

def missing(flag):
    if flag:
        x = 5
    if x & 1:
        return True
    return False

for x in (0, 1, -1, -2, 2, 5, 6, 9, -(1 << 62), (1 << 62) - 1, 2**85 + 5, True, False):
    print(probe(x), more(x), loop(x))
print(probe(Value()), events)
try:
    probe(Sub(1))
except RuntimeError as error:
    print(str(error))
try:
    missing(False)
except UnboundLocalError:
    print("unbound")
"""


def test_masked_conditions_match_cpython(tmp_path):
    source = tmp_path / "masks.py"
    binary = tmp_path / "masks"
    source.write_text(PROGRAM)
    reference = subprocess.run([sys.executable, "-I", str(source)], check=True, capture_output=True, timeout=20)
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    env = {**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"}
    run = subprocess.run([str(binary)], capture_output=True, env=env, timeout=20)
    assert (run.returncode, run.stdout, run.stderr) == (0, reference.stdout, b"")
