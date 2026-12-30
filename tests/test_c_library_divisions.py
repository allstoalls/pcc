"""The linkers supply ``div`` and its relatives, each only when a program lacks it."""
import pytest

from pcc.backend.arm64_asm_driver import assemble_file
from pcc.backend.c_library_divisions import elf_division_object, windows_division_object
from pcc.backend.darwin_c_library import library_name_objects
from pcc.backend.macho_exec import prepare_executable_object
from pcc.backend.native_object import NativeObject


def _x86_64(obj):
    return {symbol.name: bytes(obj.sections[symbol.section_index - 1].data)[symbol.value:]
            for symbol in obj.symbols if symbol.name in ("div", "ldiv", "lldiv", "imaxdiv")}


@pytest.mark.parametrize("names", [("div",), ("ldiv", "imaxdiv"), ("div", "ldiv", "lldiv", "imaxdiv")])
def test_only_the_named_functions_are_defined(names):
    for aarch64 in (False, True):
        assert set(_x86_64(elf_division_object(names, aarch64))) == set(names)
    assert {symbol.name for symbol in windows_division_object(names).symbols if symbol.external} == set(names)
    darwin, = library_name_objects({"_" + name for name in names})
    assert {symbol.name for symbol in darwin.symbols if symbol.external} == {"_" + name for name in names}


def test_long_has_the_width_of_each_target():
    linux = _x86_64(elf_division_object(("div", "ldiv"), False))
    assert linux["div"].startswith(b"\x89\xf8\x99") and linux["ldiv"].startswith(b"\x48\x89\xf8\x48\x99")
    windows = windows_division_object(("ldiv", "lldiv"))
    at = {symbol.name: symbol.value for symbol in windows.symbols if symbol.external}
    text = next(bytes(section.data) for section in windows.sections if section.name == ".text")
    assert text[at["ldiv"]:].startswith(b"\x89\xc8") and text[at["lldiv"]:].startswith(b"\x48\x89\xd0")


def test_a_macos_program_without_an_archive_gets_the_function():
    # A C++ program that needs nothing of the runtime is linked from its objects alone.
    sections, undefined = assemble_file(
        ".section __TEXT,__text,regular,pure_instructions\n.globl _main\n.p2align 2\n_main:\n  bl _div\n  ret\n")
    program = prepare_executable_object([NativeObject.from_sections(sections, undefined=undefined)])
    assert {symbol.name for symbol in program.symbols if symbol.section_index} == {"_main", "_div"}
