"""Owned reduction registry. https://docs.python.org/3.15/library/copyreg.html"""

import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


SOURCE = """import copyreg
from copyreg import dispatch_table

class Signal:
    pass

def reduce_signal(value):
    return Signal, ()

def replacement(value):
    return "replacement"

print(copyreg.pickle(Signal, reduce_signal))
print(dispatch_table is copyreg.dispatch_table, dispatch_table[Signal] is reduce_signal)
print(dispatch_table[Signal](Signal())[0] is Signal)
try:
    copyreg.pickle(Signal, 0)
except TypeError as exc:
    print(str(exc), dispatch_table[Signal] is reduce_signal)
try:
    copyreg.pickle(Signal, replacement, False)
except TypeError as exc:
    print(str(exc), dispatch_table[Signal] is replacement)
copyreg.pickle(type(Signal), reduce_signal, Signal)
print(dispatch_table[type(Signal)] is reduce_signal)
copyreg.add_extension("wire", "Signal", 98)
copyreg.add_extension("wire", "Signal", 98)
for code in [0, 98, 2147483648]:
    try:
        copyreg.add_extension("wire", "Other", code)
    except ValueError as exc:
        print(str(exc))
copyreg.remove_extension("wire", "Signal", 98)
copyreg.add_extension("wire", "Other", 98)
print(copyreg.clear_extension_cache())
"""


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_copyreg_matches_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd, monkeypatch,
):
    reference = subprocess.run(
        [sys.executable, "-I", "-c", SOURCE], capture_output=True, text=True, check=True, timeout=10,
    )
    assert not reference.stderr
    monkeypatch.setenv("PCC_OWNED_STDLIB_ONLY", "1")
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        SOURCE, reference.stdout, tmp_path, python_program_compiler, mode,
        explicit_owned_runtime, capfd, provenance_probe="2",
    )
