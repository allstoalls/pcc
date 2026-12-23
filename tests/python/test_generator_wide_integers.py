"""A generator keeps the Python integers its signature names.

A module that imports pcc.extern, or belongs to the compiler, holds plain int
locals as machine words. A function with an ``int`` parameter is exempt, and
so is a generator: its locals used to be cut to 64 bits.
"""

import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python


PROGRAM = '''from pcc.extern import c_int64


def bits(mask: int):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def shifted(values, amount: int):
    for value in values:
        wide = value << amount
        yield wide


class Row:
    def __init__(self, mask: int) -> None:
        self.mask = mask

    def bits(self, limit: int):
        rest = self.mask
        while rest:
            low = rest & -rest
            if low >> limit:
                return
            yield low
            rest ^= low


def main():
    print([value for value in bits(1 << 3 | 1 << 62 | 1 << 63 | 1 << 64 | 1 << 5000)])
    print(list(shifted([1, -3], 90)))
    print(list(Row(1 << 2 | 1 << 80 | 1 << 200).bits(100)))


main()
'''


def test_wide_locals_stay_objects(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source, output = tmp_path / "wide.py", tmp_path / "wide.ll"
    source.write_text(PROGRAM)
    compile_python(str(source), str(output), backend="self", emit_llvm_only=True)
    text = output.read_text()
    bodies = re.findall(r"^define [^\n]*@[^\n(]*bits[^\n(]*\([^\n]*\{\n(.*?)^\}", text, re.M | re.S)
    assert bodies
    for body in bodies:
        assert not re.search(r"@py_int_(?:to|as)_i64", body), body


@pytest.mark.integration
def test_wide_locals_print_what_cpython_prints(tmp_path, pcc_runtime_archive):
    source, program = tmp_path / "wide.py", tmp_path / "wide"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, check=True,
                              env=dict(os.environ, PYTHONPATH=os.getcwd())).stdout
    compile_python(str(source), str(program), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(program)], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert run.stdout == expected
