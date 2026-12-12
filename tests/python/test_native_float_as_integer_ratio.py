"""float.as_integer_ratio() on the native float object.

Python Library Reference, Built-in Types, "Additional Methods on Float":
``float.as_integer_ratio()`` returns the pair of integers whose ratio is
exactly the float, in lowest terms with a positive denominator; it raises
OverflowError on infinities and ValueError on NaNs. The native runtime
answers the attribute on any float object, so dynamic receivers, ``hasattr``
and ``getattr`` see it as CPython's do (pcc/stdlib/fractions.py constructs a
Fraction from a float through it). An attribute read on a receiver lowered as
a native scalar (``(0.375).as_integer_ratio``) reads it from the boxed float.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

PROGRAM = '''def ratio(value):
    return value.as_integer_ratio()


def typed(value: float):
    numerator, denominator = value.as_integer_ratio()
    return numerator, denominator


values = [0.0, -0.0, 1.0, -2.5, 0.1, 3.141592653589793, 1e300, -1e-300,
          5e-324, 1.7976931348623157e308, 2.2250738585072014e-308, 2.0 ** 52,
          2.0 ** 53 + 2]
for value in values:
    print(repr(value), ratio(value), typed(value) == ratio(value))
print(hasattr(1.5, "as_integer_ratio"), getattr(0.75, "as_integer_ratio")())
method = (0.375).as_integer_ratio
print(method())
scale = 2.0
print([(value * scale).as_integer_ratio for value in (0.5, 1.5)][1]())
for bad in (float("inf"), float("-inf"), float("nan")):
    try:
        ratio(bad)
    except (OverflowError, ValueError) as error:
        print(type(error).__name__, error)
try:
    method(1)
except TypeError as error:
    print("TypeError", error)
'''


def test_typed_float_receiver_calls_the_native_method():
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(PROGRAM, "float_ratio.py", "float_ratio"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    text = str(codegen.generate(module))
    match = re.search(r"^define [^\n]*@user_float_ratio_typed\(.*?^}", text, re.M | re.S)
    assert match is not None
    assert "strict.nolib.stub" not in match.group(0)
    assert not re.search(r"\bcall [^\n]*@py_cpy_", match.group(0))


def test_float_as_integer_ratio_program_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "float_ratio.py"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    assert "OverflowError cannot convert Infinity to integer ratio" in reference.stdout
    assert "ValueError cannot convert NaN to integer ratio" in reference.stdout
    executable = tmp_path / "float_ratio"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == reference.stdout.splitlines()
