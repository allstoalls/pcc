"""if_nametoindex and if_indextoname of static Linux programs, over a kernel that the test plays."""
import ast
import struct
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/freestanding_linux_interfaces.py"
INTERFACES = {b"lo": 1, b"eth0": 7, b"abcdefghijklmno": 300}
NUMBERS = {b"x86_64": (41, 16, 3), b"aarch64": (198, 29, 57)}


class _Pointer:
    def __init__(self, data):
        self.data = data


def _module(machine, *, refused=0):
    """The functions of the module, the open descriptors and the reported errors."""
    socket, ioctl, close = NUMBERS[machine]
    opened, errors = [], []

    def syscall6(number, *words):
        if number == socket:
            assert words == (1, 2 | 0o2000000, 0, 0, 0, 0)  # AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC
            if refused:
                return -refused
            opened.append(5)
            return 5
        if number == close:
            opened.remove(words[0])
            return 0
        assert number == ioctl and words[0] in opened
        record = words[2].data
        name = bytes(record[:16]).split(b"\0")[0]
        if words[1] == 0x8933:  # SIOCGIFINDEX
            if name not in INTERFACES:
                return -19
            record[16:20] = struct.pack("<i", INTERFACES[name])
            return 0
        assert words[1] == 0x8910  # SIOCGIFNAME
        index = struct.unpack("<i", bytes(record[16:20]))[0]
        found = [name for name, number in INTERFACES.items() if number == index]
        if not found:
            return -19
        record[:16] = found[0].ljust(16, b"\0")
        return 0

    def memcpy(target, source, size):
        target.data[:size] = source.data[:size]

    names = {
        "i64": int, "c_ptr": object, "syscall6": syscall6, "pcc_errno_set": errors.append, "null": lambda: None,
        "target_platform_machine": lambda: _Pointer(machine + b"\0"), "ptr_to_int": lambda pointer: pointer,
        "stack_alloc": lambda size: _Pointer(bytearray(b"\xAA" * size)), "memcpy": memcpy,
        "memset": lambda pointer, value, size: pointer.data.__setitem__(slice(0, size), bytes([value]) * size),
        "load_i8": lambda pointer, offset: (pointer.data[offset] ^ 128) - 128,
        "load_i32": lambda pointer, offset: struct.unpack("<i", bytes(pointer.data[offset:offset + 4]))[0],
        "store_i32": lambda pointer, offset, value: pointer.data.__setitem__(
            slice(offset, offset + 4), struct.pack("<i", value)),
    }
    tree = ast.parse(SOURCE.read_text())
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    for node in tree.body:
        node.decorator_list = []
    exec(compile(tree, str(SOURCE), "exec"), names)
    return names, opened, errors


@pytest.mark.parametrize("machine", sorted(NUMBERS))
def test_names_and_indexes(machine):
    names, opened, errors = _module(machine)
    for name, index in INTERFACES.items():
        assert names["if_nametoindex_c"](_Pointer(name + b"\0")) == index
        out = _Pointer(bytearray(16))
        assert names["if_indextoname_c"](index, out) is out
        assert bytes(out.data).rstrip(b"\0") == name
    assert not opened and not errors


@pytest.mark.parametrize("machine", sorted(NUMBERS))
def test_errors_of_glibc(machine):
    names, opened, errors = _module(machine)
    assert names["if_nametoindex_c"](_Pointer(b"eth1\0")) == 0
    assert names["if_nametoindex_c"](_Pointer(b"abcdefghijklmnop\0")) == 0  # Longer than an interface name can be.
    assert names["if_indextoname_c"](9, _Pointer(bytearray(16))) is None
    assert errors == [19, 19, 6] and not opened
    names, opened, errors = _module(machine, refused=24)
    assert names["if_nametoindex_c"](_Pointer(b"lo\0")) == 0
    assert names["if_indextoname_c"](1, _Pointer(bytearray(16))) is None
    assert errors == [24, 24] and not opened
