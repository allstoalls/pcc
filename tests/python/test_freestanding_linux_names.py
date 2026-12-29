"""fnmatch, getpwuid and the C locale's characters of static Linux programs.

``tests/c/test_common_c_library_functions.py`` runs a C program over them.
"""
import ast
import ctypes
import random
from pathlib import Path

import pytest

from pcc.backend.elf_x86_64 import parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from tests.owned_runtime_c_fixture import runtime_ir

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "pcc/runtime/py/freestanding_linux_names.py"
PATHNAME, NOESCAPE, PERIOD, LEADING_DIR, CASEFOLD = 1, 2, 4, 8, 16


class _Pointer:
    def __init__(self, data, base=0):
        self.data, self.base = data, base


MULTIBYTE = SOURCE.with_name("freestanding_posix_multibyte.py")
PATTERN = SOURCE.with_name("freestanding_posix_fnmatch.py")


def _module(calls=(), target=b"linux"):
    """The module's functions over byte arrays and a list of kernel results."""
    calls, errors, entry, globals_ = list(calls), [], _Pointer({}), {}

    def syscall6(number, *words):
        if number == 3:  # close
            return 0
        result = calls.pop(0)
        if number == 0 and isinstance(result, bytes):
            words[1].data[:len(result)] = result
            return len(result)
        return result

    def store(pointer, offset, value):
        pointer.data[pointer.base + offset] = value

    names = {
        "i64": int, "c_ptr": object, "syscall6": syscall6, "pcc_errno_set": errors.append,
        "target_sys_platform": lambda: _Pointer(target),
        "target_platform_machine": lambda: _Pointer(b"x86_64"), "null": lambda: None,
        "cstr": lambda text: _Pointer(text.encode() + b"\0"), "ptr_is_null": lambda value: value is None,
        "load_i8": lambda pointer, offset: (pointer.data[pointer.base + offset] ^ 128) - 128,
        "ptr_add": lambda pointer, offset: _Pointer(pointer.data, pointer.base + offset),
        "store_i8": store, "store_i32": store, "store_ptr": store,
        "malloc": lambda size: _Pointer(bytearray(size)), "stack_alloc": lambda size: _Pointer(bytearray(size)),
        "global_addr": lambda name: entry, "global_load_ptr": globals_.get, "global_store_ptr": globals_.__setitem__,
    }
    tree = ast.parse(SOURCE.read_text() + "\n" + PATTERN.read_text() + "\n" + MULTIBYTE.read_text())
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    for node in tree.body:
        node.decorator_list = []
    exec(compile(tree, str(SOURCE), "exec"), names)
    return names, entry, errors


MATCH = _module()[0]["fnmatch_c"]
DARWIN_MATCH = _module(target=b"darwin")[0]["fnmatch_c"]


def _matches(pattern, text, flags=0):
    return MATCH(_Pointer(pattern.encode() + b"\0"), _Pointer(text.encode() + b"\0"), flags) == 0


@pytest.mark.parametrize("pattern, text, flags, expected", [
    ("a*c", "abbc", 0, True), ("a*c", "abcb", 0, False), ("*", "", 0, True), ("?", "", 0, False),
    ("*a*b", "xaxabxb", 0, True), ("[a-c]x", "bx", 0, True), ("[!a-c]x", "bx", 0, False), ("[]x]", "]", 0, True),
    ("[a", "[a", 0, True), ("[[:digit:]]*", "7up", 0, True), ("[[:upper:]]", "a", 0, False),
    ("a*", "a/b", 0, True), ("a*", "a/b", PATHNAME, False), ("a?b", "a/b", PATHNAME, False),
    ("*.c", ".c", 0, True), ("*.c", ".c", PERIOD, False), (".*", ".c", PERIOD, True), ("a/*", "a/.b", PERIOD, True),
    ("a/*", "a/.b", PERIOD | PATHNAME, False), (r"\*", "*", 0, True), (r"\*", "x", 0, False),
    (r"\*", r"\x", NOESCAPE, True), ("ab", "ab/c", LEADING_DIR, True), ("ab", "abc", LEADING_DIR, False),
    ("aB[C-D]", "AbC", CASEFOLD, True), ("aB", "ab", 0, False),
])
def test_file_name_patterns(pattern, text, flags, expected):
    assert _matches(pattern, text, flags) is expected
    if not flags & (LEADING_DIR | CASEFOLD):
        mac_flags = (flags & PERIOD) | (2 if flags & PATHNAME else 0) | (1 if flags & NOESCAPE else 0)
        result = DARWIN_MATCH(_Pointer(pattern.encode() + b"\0"), _Pointer(text.encode() + b"\0"), mac_flags)
        assert (result == 0) is expected


@pytest.mark.pcc_gate(platforms=("linux",))
def test_file_name_patterns_against_the_c_library():
    reference = ctypes.CDLL(None).fnmatch
    pick = random.Random(205)
    pieces = ["a", "b", "B", ".", "/", "*", "?", "-", "[ab]", "[!a]", "[a-c]", "[[:alpha:]]", "\\*", "\\a", "]", "[]a]"]
    differences = []
    for _ in range(40000):
        pattern = "".join(pick.choices(pieces, k=pick.randrange(6)))
        text = "".join(pick.choices("abB./*-]", k=pick.randrange(7)))
        flags = pick.randrange(32)
        expected = reference(pattern.encode(), text.encode(), flags) == 0
        if _matches(pattern, text, flags) is not expected:
            differences.append((pattern, text, flags, expected))
    assert differences == []


LINES = b"root:x:0:0:root:/root:/bin/sh\nbad:x:1000\njo:x:1000:20:Jo,,:/home/jo:/bin/zsh\nend:x:7:8:::"


def _user(entry, field):
    pointer = entry.data[field]
    return bytes(pointer.data[pointer.base:]).split(b"\0")[0]


@pytest.mark.parametrize("size", (1, 7, 1024))
def test_users_are_read_from_the_database(size):
    chunks = [LINES[start:start + size] for start in range(0, len(LINES), size)] + [0, 0]
    module, entry, errors = _module([3, *chunks])
    assert module["getpwuid_c"](1000) is entry
    assert [_user(entry, field) for field in (0, 8, 24, 32, 40)] == [b"jo", b"x", b"Jo,,", b"/home/jo", b"/bin/zsh"]
    assert (entry.data[16], entry.data[20], errors) == (1000, 20, [])
    # The last line has no newline.
    module, entry, errors = _module([3, *chunks])
    assert module["getpwuid_c"](7) is entry and _user(entry, 32) == b"" and errors == []
    module, entry, errors = _module([3, *chunks])
    assert module["getpwuid_c"](5) is None and errors == []


def test_a_missing_database_sets_errno_and_a_long_line_is_skipped():
    module, _entry, errors = _module([-2])
    assert module["getpwuid_c"](0) is None and errors == [2]
    long = b"x" * 1024
    module, entry, errors = _module([3, long, long, long, long, long, b"\njo:x:5:5::/:/s\n", 0, 0])
    assert module["getpwuid_c"](5) is entry and _user(entry, 0) == b"jo" and errors == []


def test_every_byte_is_a_character():
    module, _entry, _errors = _module()
    output = _Pointer({})
    convert = module["mbrtowc_c"]
    assert convert(output, _Pointer(b"\xe9\0"), 2, None) == 1 and output.data == {0: 0xe9}
    assert convert(output, _Pointer(b"\0"), 1, None) == 0 and output.data == {0: 0}
    assert convert(output, _Pointer(b"a"), 0, None) == -2 and convert(output, None, 1, None) == 0
    assert module["mbrlen_c"](_Pointer(b"ab"), 2, None) == 1


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"))
def test_the_module_only_needs_owned_runtime_services(tmp_path, target):
    from pcc.frontends.python.owned_runtime_build import runtime_modules

    output = tmp_path / "freestanding_linux_names.ll"
    runtime_ir(PATTERN, output, target)
    pattern = parse_relocatable(emit_owned_object(output.read_text(), target)).symbols
    assert "fnmatch" in {s.name for s in pattern if s.section_index}
    assert not {s.name for s in pattern if not s.section_index and s.name}
    assert "freestanding_posix_fnmatch" in runtime_modules(str(ROOT / "pcc/runtime"), target)
    runtime_ir(MULTIBYTE, output, target)
    conversion = parse_relocatable(emit_owned_object(output.read_text(), target)).symbols
    assert {"mbrtowc", "mbrlen"} <= {s.name for s in conversion if s.section_index}
    assert not {s.name for s in conversion if not s.section_index and s.name}
    assert "freestanding_posix_multibyte" in runtime_modules(str(ROOT / "pcc/runtime"), target)
    runtime_ir(SOURCE, output, target)
    symbols = parse_relocatable(emit_owned_object(output.read_text(), target)).symbols
    assert {"getpwuid", "endpwent"} <= {
        symbol.name for symbol in symbols if symbol.section_index != 0}
    assert {symbol.name for symbol in symbols if symbol.section_index == 0 and symbol.name} == {
        "pcc_errno_set", "malloc"}
    assert "freestanding_linux_names" in runtime_modules(str(ROOT / "pcc/runtime"), target)
