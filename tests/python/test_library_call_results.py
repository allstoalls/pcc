"""Results of library calls and nested powers used directly as operands, against CPython."""
import os
from pathlib import Path
import subprocess
import sys

import pytest


DEDENT = '''import textwrap

ITEMS = [("a", "  one\\n  two\\n"), ("b", "  x\\n")]


def show(doc):
    s = textwrap.dedent(doc).strip()
    t = textwrap.dedent(doc).replace("\\n", "|")
    print(s, t, textwrap.dedent(f"""
        {s}
          deeper"""))


for _name, doc in ITEMS:
    show(doc)

for value in (5, None):
    try:
        textwrap.dedent(value)
    except TypeError as error:
        print(error)
'''

REDUCE = '''from functools import reduce


def last(paths, tail):
    return reduce(lambda a, b: a + b, [[p, tail] for p in paths], [])


def outer(items):
    def inner():
        return [x for x in reduce(lambda a, b: a + b, items)]
    return inner()


print(last(["a", "b"], "z"), outer([[1], [2, 3]]))
print(sorted(reduce(lambda a, b: a + b, [[3], [1]], [])), reduce(lambda a, b: a + b, "xyz"))
print(reduce(lambda a, b: a * b, (n for n in range(1, 6))), reduce(max, [3, 9, 4]))
try:
    reduce(lambda a, b: a, [])
except TypeError as error:
    print(error)
'''

POWER = '''class Power:
    def __init__(self, value):
        self.value = value

    def __pow__(self, exponent):
        if exponent == 0:
            return Power(1)
        if exponent == 1:
            return self
        if isinstance(exponent, int) and exponent > 1:
            half = self ** (exponent // 2)
            return Power(half.value * half.value * (self.value if exponent % 2 else 1))
        return (self ** (-exponent)) ** 1


print((Power(3) ** -5).value)
print((2 ** 3) ** 2, (2.0 ** 3) ** -1)


def nested(a, b, c):
    return (a ** b) ** c


print(nested(2, 3, 2), nested(2, -1, 2), nested(1.5, 2, 2), nested(Power(2), 3, 2).value)


def augmented():
    a = 2
    a **= (2 ** -1) + 0.0
    b = 2
    b **= (2 ** -1) + 0j
    c = 2
    c **= (3 ** 2) ** 1
    return a, b, c


print(augmented())
'''

PROGRAMS = {
    "dedent": DEDENT,
    "reduce": REDUCE,
    "power": POWER,
}
# The old itertools_program.py was moved in full into
# fixtures/native/library_itertools.py (now a larger differential witness).
# test_native_library_ports owns that canonical program; do not schedule it twice.
for _name in ("operator_module", "generator_expression", "file_classes", "text_conversion",
              "dict_view_comparison", "locals", "container_mixins", "number_tower", "number_registration",
              "method_value", "code_type", "builtins_module", "secrets", "abc_module",
              "inspect_signature", "functools_partial", "zip_writing", "exit_stack", "percent_number", "handled_in_exit",
              "assigned_streams", "reduction", "complex_members"):
    PROGRAMS[_name] = (Path(__file__).parent / (_name + "_program.py")).read_text()


@pytest.mark.integration
@pytest.mark.parametrize("program", list(PROGRAMS.values()), ids=list(PROGRAMS))
def test_results_match_cpython(tmp_path, program, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "main.py"
    main.write_text(program)
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")
