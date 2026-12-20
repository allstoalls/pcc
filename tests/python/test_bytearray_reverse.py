"""Python Library Reference, Built-in Types, Mutable Sequence Types, s.reverse()."""
import pytest

from tests.python.owned_regression_support import (
    assert_owned_program, assert_reference_program, explicit_owned_runtime,
)


PROGRAM = r'''def flip(buf):
    return buf.reverse()

def main():
    for initial in (b'', b'\x00', b'\x00\xff', b'12\x8034'):
        data = bytearray(initial)
        alias = data
        reverse = data.reverse
        assert reverse() is None
        assert data is alias
        print(bytes(alias))
        assert flip(alias) is None
        assert bytes(data) == initial
    digits = bytearray()
    reverse = digits.reverse
    digits.extend(b'0123456789')
    view = memoryview(digits)
    assert digits.reverse() is None
    print(bytes(view))
    assert reverse() is None
    print(bytes(view))
    assert bytearray.reverse(digits) is None
    print(bytes(view))
    try:
        reverse(7)
    except TypeError as error:
        print(str(error))
    try:
        bytearray.reverse(b'')
    except TypeError as error:
        print(str(error))
    print(hasattr(b'x', 'reverse'))
    items = [1, 2]
    items.reverse()
    print(items)

main()
'''

EXPECTED = r'''b''
b'\x00'
b'\xff\x00'
b'43\x8021'
b'9876543210'
b'0123456789'
b'9876543210'
bytearray.reverse() takes no arguments (1 given)
descriptor 'reverse' for 'bytearray' objects doesn't apply to a 'bytes' object
False
[2, 1]
'''


def test_bytearray_reverse_reference(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
def test_bytearray_reverse_native(python_program_compiler, request,
                                  explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path, python_program_compiler, mode,
                         explicit_owned_runtime, capfd)
