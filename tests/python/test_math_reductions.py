"""math.fsum, hypot and sumprod in the Python Library Reference."""
import subprocess
import sys

import pytest


PROGRAM = r'''
import math


class Items(tuple):
    def __iter__(self):
        print("iterate")
        return iter((8, 9))


class Number:
    def __float__(self):
        print("convert")
        return 3.25


values = (1e16, 1, -1e16)
for seq in ((), (-0.0,), values, (1e-16, 1, 1e16), (-1e-16, -1, -1e16),
            (1e300, 1e-280, 1e-270, -1e300), (5e-324, 5e-324, -5e-324),
            (2**53, -2**53, 1), (2**53 + 3, 2, -2**53), (1, Number(), 1),
            values * 10 + (0, 1), values * 11, Items((1, 2)), (float("inf"), 3)):
    print(math.fsum(seq).hex())
for seq in ((1e308, 1e308, -1e308), (math.inf, -math.inf)):
    try:
        math.fsum(seq)
    except Exception as error:
        print(type(error).__name__, str(error))
for seq in ((), (0, 0), (-3, 4), (2, 3, 4), (5e-324, 5e-324), (1e308, 1e308),
            (1e16, 1e16, 1e9), (1.125, -2.25, 3.5, 4.0), (0.1, 0.2, 0.3)):
    print(math.hypot(*seq).hex(), math.dist(seq, (0,) * len(seq)).hex())
for left, right in (((), ()), ((2, 3), (5, -7)), ((2**30,), (2**30,)),
                    ((2**30 + 1,), (-2**30,)), ((-2**30,) * 3, (2**30,) * 3),
                    ((1, 2**90), (4, 2**60)), ((1.25, 2), (2, 3)),
                    (Items((1, 2)), (3, 4)), ((1, True), (2, False))):
    print(math.sumprod(left, right))
try:
    math.sumprod((1, 2), (3,))
except ValueError as error:
    print(str(error))
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_reduction_bits_and_fallbacks(tmp_path, python_program_compiler, pcc_runtime_archive):
    source, binary = tmp_path / "numbers.py", tmp_path / "numbers"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], check=True, text=True,
                              capture_output=True, timeout=20).stdout
    assert expected.count("convert") == 1 and expected.count("iterate") == 2
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], text=True, capture_output=True, timeout=20)
    assert (actual.returncode, actual.stderr) == (0, "")
    assert actual.stdout.splitlines() == expected.splitlines()
