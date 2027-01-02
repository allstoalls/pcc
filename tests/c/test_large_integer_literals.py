"""A decimal literal above the signed range has the type unsigned long long.

C23 6.4.4.1 gives it no standard type. GCC and Clang warn and use the unsigned
type, and generated C such as Cython's ``((int64_t)9223372036854775808)``
relies on that.
"""

import shutil
import subprocess
import sys

import pytest

from pcc.frontends.c.c_abi_layout import integer_literal_type_name


PROGRAM = r"""
#include <stdint.h>
#include <stdio.h>

static const int64_t lowest = ((int64_t)9223372036854775808);
static const int32_t narrow = ((int32_t)2147483648);
static int64_t minus_one = (int64_t)18446744073709551615;
static unsigned long long half = 9223372036854775808;
static double real = 9223372036854775808;
static int positive = 9223372036854775808 > 0;
static int array[(9223372036854775808 > 0) ? 2 : 1];

int main(void) {
    long long local = 9223372036854775808;
    printf("%lld %d %lld %llu %.1f\n", (long long)lowest, narrow, (long long)minus_one, half, real);
    printf("%d %d %lld %d\n", positive, (int)sizeof array, local, (int)sizeof(9223372036854775808));
    printf("%d\n", _Generic(9223372036854775807, long: 1, long long: 1, default: 0));
    return 0;
}
"""
EXPECTED = (
    "-9223372036854775808 -2147483648 -1 9223372036854775808 9223372036854775808.0\n"
    "1 8 -9223372036854775808 8\n"
    "1\n"
)


@pytest.mark.parametrize(("literal", "name"), [
    ("9223372036854775807", "long"),
    ("9223372036854775808", "unsigned long long"),
    ("18446744073709551615", "unsigned long long"),
    ("9223372036854775808u", "unsigned long"),
    ("0x8000000000000000", "unsigned long"),
])
def test_the_type_of_a_large_literal(literal, name):
    assert integer_literal_type_name(literal, "arm64-apple-darwin") == name


@pytest.mark.parametrize("literal", ["18446744073709551616", "0x10000000000000000", "18446744073709551616ull"])
def test_a_literal_wider_than_64_bits_is_refused(literal):
    with pytest.raises(ValueError, match="integer literal exceeds"):
        integer_literal_type_name(literal, "arm64-apple-darwin")


@pytest.mark.parametrize("compiler", ["pcc", "reference"])
def test_a_program_with_large_literals(tmp_path, compiler):
    source, binary = tmp_path / "literals.c", tmp_path / "literals"
    source.write_text(PROGRAM)
    if compiler == "pcc":
        # A cached unit is not compiled, and would not warn.
        command = [sys.executable, "-m", "pcc", "--backend=self", "--no-cache", str(source), "-o", str(binary)]
    elif shutil.which("clang") is None:
        pytest.skip("no Clang; GCC gives the largest literal the type __int128")
    else:
        command = ["clang", "-w", str(source), "-o", str(binary)]
    built = subprocess.run(command, capture_output=True, text=True, timeout=120)
    assert built.returncode == 0, built.stderr
    if compiler == "pcc":
        assert built.stderr.count("warning: integer literal 9223372036854775808 is too large") == 1
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout) == (0, EXPECTED)
