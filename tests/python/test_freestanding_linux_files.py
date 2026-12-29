"""C file calls of static Linux programs: kernel arguments, errno and symbols.

``tests/c/test_common_c_library_functions.py`` runs a C program over them.
"""
import ast
from pathlib import Path

import pytest

from pcc.backend.elf_x86_64 import parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from tests.owned_runtime_c_fixture import runtime_ir

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "pcc/runtime/py/freestanding_linux_files.py"
CWD = -100
# C name -> arguments, x86-64 number, AArch64 number, kernel arguments.
CALLS = {
    "access": (("p", 4), 269, 48, (CWD, "p", 4)),
    "stat": (("p", "out"), 262, 79, (CWD, "p", "out")),
    "lstat": (("p", "out"), 262, 79, (CWD, "p", "out", 256)),
    "fstat": ((3, "out"), 5, 80, (3, "out")),
    "unlink": (("p",), 263, 35, (CWD, "p", 0)),
    "rmdir": (("p",), 263, 35, (CWD, "p", 512)),
    "readlink": (("p", "out", 9), 267, 78, (CWD, "p", "out", 9)),
    "fchmod": ((3, 0o640), 91, 52, (3, 0o640)),
    "fchown": ((3, 1, -1), 93, 55, (3, 1, -1)),
    "chown": (("p", 1, -1), 260, 54, (CWD, "p", 1, -1)),
    "rename": (("p", "q"), 264, 38, (CWD, "p", CWD, "q")),
    "fsync": ((3,), 74, 82, (3,)),
    "ftruncate": ((3, 1 << 33), 77, 46, (3, 1 << 33)),
    "pread": ((3, "out", 9, 1 << 33), 17, 67, (3, "out", 9, 1 << 33)),
    "pwrite": ((3, "out", 9, 1 << 33), 18, 68, (3, "out", 9, 1 << 33)),
    "utimes": (("p", None), 280, 88, (CWD, "p", None)),
    "gettimeofday": (("out", None), 96, 169, ("out", None)),
    "getuid": ((), 102, 174, ()),
    "geteuid": ((), 107, 175, ()),
}


def _module(machine, raw):
    calls, errors = [], []

    def syscall6(*words):
        calls.append(words)
        return raw

    memory = {}
    namespace = {
        "i64": int, "c_ptr": object, "syscall6": syscall6, "pcc_errno_set": errors.append,
        "target_platform_machine": lambda: machine,
        "load_i8": lambda text, offset: ord(text[offset]),
        "null": lambda: None, "ptr_is_null": lambda value: value is None,
        "stack_alloc": lambda size: memory,
        "store_i64": lambda target, offset, value: target.__setitem__(offset, value),
        "load_i64": lambda source, offset: source[offset // 8],
    }
    tree = ast.parse(SOURCE.read_text())
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    for node in tree.body:
        node.decorator_list = []
    exec(compile(tree, str(SOURCE), "exec"), namespace)
    return namespace, calls, errors


@pytest.mark.parametrize("machine", ("x86_64", "aarch64"))
@pytest.mark.parametrize("name", CALLS)
def test_calls_pass_kernel_arguments_and_errno(machine, name):
    arguments, x86_64, aarch64, expected = CALLS[name]
    number = aarch64 if machine == "aarch64" else x86_64
    words = (number,) + expected + (0,) * (6 - len(expected))
    for raw in (0, 7, -2):
        module, calls, errors = _module(machine, raw)
        result = module[name + "_c"](*arguments)
        assert calls == [words]
        if name in ("getuid", "geteuid"):  # They always succeed.
            assert result == raw and errors == []
            continue
        assert result == (-1 if raw < 0 else raw)
        assert errors == ([-raw] if raw < 0 else [])


def test_utimes_converts_microseconds():
    module, calls, _errors = _module("x86_64", 0)
    assert module["utimes_c"]("p", (11, 22, 33, 44)) == 0
    assert calls == [(280, CWD, "p", {0: 11, 8: 22000, 16: 33, 24: 44000}, 0, 0, 0)]


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"))
def test_the_module_only_needs_owned_runtime_services(tmp_path, target):
    from pcc.frontends.python.owned_runtime_build import runtime_modules

    output = tmp_path / "freestanding_linux_files.ll"
    runtime_ir(SOURCE, output, target)
    symbols = parse_relocatable(emit_owned_object(output.read_text(), target)).symbols
    assert set(CALLS) <= {symbol.name for symbol in symbols if symbol.section_index != 0}
    assert {symbol.name for symbol in symbols if symbol.section_index == 0 and symbol.name} == {
        "pcc_errno_set", "pcc_stdio_fdopen", "memcpy", "strlen",
    }
    # fdopen/tmpfile/tmpnam use only explicit owned services.
    for module, names in (("freestanding_errno", ("pcc_errno_set",)),
                          ("freestanding_stdio", ("pcc_stdio_fdopen",)),
                          ("freestanding_mem_str", ("memcpy", "strlen"))):
        member=ROOT/"pcc/runtime/py"/(module+".py")
        member_ir=runtime_ir(member,tmp_path/(module+".ll"),target)
        owned=parse_relocatable(emit_owned_object(member_ir.read_text(),target)).symbols
        assert set(names) <= {symbol.name for symbol in owned if symbol.section_index!=0}
    assert "freestanding_linux_files" in runtime_modules(str(ROOT / "pcc/runtime"), target)
