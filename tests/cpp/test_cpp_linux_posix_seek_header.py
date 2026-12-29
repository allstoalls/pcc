"""Owned Linux LP64 POSIX seek declarations, not general unistd coverage."""
from pathlib import Path
import subprocess

import pytest

from pcc.backend.elf_x86_64 import parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

TARGETS = ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu")
SOURCE = """
#include <sys/types.h>
#include <unistd.h>
#include <sys/types.h>
#include <unistd.h>
off_t seek_current(int fd, off_t delta) {
    return lseek(fd, delta, SEEK_CUR);
}
int widths(void) {
    return int(sizeof(off_t) + sizeof(ssize_t) + sizeof(size_t));
}
"""


@pytest.mark.parametrize("target", TARGETS)
def test_owned_linux_posix_types_retains_signed_offset_and_c_linkage(target):
    parser = CppParser(target_triple=target)
    parser.parse(preprocess_cpp(SOURCE, target_triple=target))
    for name, expected in (("off_t", "long"), ("ssize_t", "long"),
                           ("size_t", "unsigned long")):
        assert parser.scope.names[name].kind == "type"
        assert parser.scope.names[name].dtype == expected
    seek = parser.scope.names["lseek"].overloads[0]
    assert seek.language_linkage == "C" and seek.c_name == "lseek"
    assert seek.dtype == "long" and seek.parameters == ("int", "long", "int")
    assert not seek.defined
    assert "vfork" not in parser.scope.names and "key_t" not in parser.scope.names


@pytest.mark.parametrize("target", TARGETS)
def test_owned_linux_posix_seek_native_object_keeps_i64_offset(target, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("owned C++ seek declaration invoked an external compiler")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    evaluator = CEvaluator(target_triple=target, backend="self")
    units = evaluator.compile_translation_units(
        [TranslationUnit("seek.cpp", None, SOURCE)], use_compile_cache=False,
        use_system_cpp=False, frontend_opt_level=0)
    text = units[0][1]
    assert "@lseek(i32" in text and "i64" in text and "@lseek" in text
    assert "declare i64 @lseek(i32, i64, i32)" in text
    obj = parse_relocatable(emit_owned_object(text, target))
    unresolved = [symbol.name for symbol in obj.symbols if symbol.name and not symbol.section_index]
    assert "lseek" in unresolved
    assert not any(name.startswith("_Z5lseek") for name in unresolved)


@pytest.mark.parametrize("target", ("x86_64-pc-windows-msvc", "x86_64-w64-windows-gnu"))
def test_windows_has_offsets_of_64_bits_although_its_long_has_32(target):
    text = preprocess_cpp("#include <sys/types.h>\n", target_triple=target)
    assert "using off_t = long long;" in text and "using ssize_t = long long;" in text


@pytest.mark.parametrize("target,mangled", (
    ("arm64-apple-darwin", "_Z1fxl"), ("x86_64-unknown-linux-gnu", "_Z1fll")))
def test_posix_types_keep_the_platform_identity(target, mangled):
    parser = CppParser(target_triple=target)
    parser.parse(preprocess_cpp("#include <sys/types.h>\nint f(off_t,ssize_t);", target_triple=target))
    function, = parser.scope.names["f"].overloads
    assert function.c_name == mangled


def test_no_unrelated_posix_runtime_declarations_are_invented():
    parser = CppParser(target_triple=TARGETS[0])
    with pytest.raises(CppDiagnostic):
        parser.parse(preprocess_cpp("#include <unistd.h>\nint f(){return vfork();}", target_triple=TARGETS[0]))


def test_cpp_seek_decl_matches_existing_typed_runtime_export():
    import ast
    source = (Path(__file__).resolve().parents[2] /
              "pcc/runtime/py/freestanding_linux_libc.py").read_text()
    functions = [node for node in ast.parse(source).body
                 if isinstance(node, ast.FunctionDef) and node.name == "lseek_c"]
    assert len(functions) == 1
    owner = functions[0]
    exports = [decorator for decorator in owner.decorator_list
               if isinstance(decorator, ast.Call)
               and isinstance(decorator.func, ast.Name)
               and decorator.func.id == "c_abi_typed_export"]
    assert len(exports) == 1 and not exports[0].keywords
    assert tuple(ast.literal_eval(argument) for argument in exports[0].args) == (
        "lseek", "i64", ("i32", "i64", "i32"))
