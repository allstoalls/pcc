"""Adjacent literals join after their escape sequences are read (C11 5.1.1.2)."""

import pytest

from pcc.frontends.c.parse.plyparser import join_string_literals
from tests.owned_c_execution import compile_and_run_owned_c

SOURCE = r"""
#include <string.h>
int main(void) {
    const char octal[] = "z\0""23\0", hex[] = "\x1""b";
    if (sizeof octal != 6 || memcmp(octal, "z\0" "23", 5) || octal[2] != '2') return 1;
    return sizeof hex == 3 && hex[0] == 1 && hex[1] == 'b' ? 0 : 2;
}
"""


@pytest.mark.parametrize("left, right, joined", [
    (r'"z\0"', r'"23\0"', r'"z\00023\0"'),
    (r'"\x1"', '"b"', r'"\001b"'),
    (r'"\xff"', '"f"', r'"\377f"'),
    (r'"\\1"', '"7"', r'"\\17"'),
    (r'"\\\1"', '"7"', r'"\\\0017"'),
    (r'"\123"', '"4"', r'"\1234"'),
    (r'"\1"', '""', r'"\1"'),
    (r'L"\x41"', 'L"1"', r'L"\1011"'),
    (r'L"\x20ac"', 'L"b7"', r'L"\x20ac\1427"'),
    (r'L"\x20ac"', 'L"z"', r'L"\x20acz"'),
    ('"a"', '"b"', '"ab"'),
])
def test_a_trailing_escape_takes_no_digit_from_the_next_literal(left, right, joined):
    assert join_string_literals(left, right) == joined


def test_joined_literals_keep_their_bytes():
    result = compile_and_run_owned_c(SOURCE)
    assert result.returncode == 0, result
