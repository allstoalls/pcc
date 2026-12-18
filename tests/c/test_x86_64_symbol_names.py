"""C names that x86-64 assembly would read as registers or operators."""

import pytest

from pcc.backend.coff_x86_64_layout import parse_object
from pcc.backend.elf_x86_64 import SHN_UNDEF, parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.x86_64_symbol_names import (
    _RESERVED_NAMES,
    assembly_symbol_name,
    object_symbol_name,
)
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

LINUX = "x86_64-unknown-linux-gnu"
WINDOWS = "x86_64-pc-windows-msvc"
# The last name is how the assembly text spells `eq`; it is a C name as well.
NAMES = sorted(_RESERVED_NAMES) + ["EQ", "Rax", "__pcc_sym_eq"]

DEFINED = {
    "function": "int {0}(int a) {{ return a + {1}; }}",
    "data": "int {0} = {1};",
    "thread-local": "_Thread_local int {0} = {1};",
}
# Each use reads or calls every name, so each must appear in a relocation.
USED = {
    "call": ("int {0}(int);", "s += {0}(s);"),
    "address": ("int {0}(int);", "s += (long)&{0};"),
    "data": ("extern int {0};", "s += {0}; {0} = s;"),
    "thread-local": ("extern _Thread_local int {0};", "s += {0};"),
}


def _object(source, target, opt=0):
    units = CEvaluator(target_triple=target, backend="self").compile_translation_units(
        [TranslationUnit("symbol_names.c", None, source)],
        use_system_cpp=False, use_compile_cache=False, frontend_opt_level=opt)
    return emit_owned_object(units[0][1], target)


@pytest.mark.parametrize("opt", (0, 2))
@pytest.mark.parametrize("kind", DEFINED)
def test_definitions_keep_the_source_name(kind, opt):
    source = "\n".join(DEFINED[kind].format(name, i) for i, name in enumerate(NAMES))
    symbols = [symbol for symbol in parse_relocatable(_object(source, LINUX, opt)).symbols
               if symbol.name]
    assert sorted(symbol.name for symbol in symbols) == sorted(NAMES)
    assert all(symbol.section_index != SHN_UNDEF for symbol in symbols)


@pytest.mark.parametrize("opt", (0, 2))
@pytest.mark.parametrize("kind", USED)
def test_external_references_keep_the_source_name(kind, opt):
    declare, use = USED[kind]
    source = "\n".join(declare.format(name) for name in NAMES) + "\nlong user(long s) {\n" + (
        "\n".join(use.format(name) for name in NAMES)) + "\nreturn s; }\n"
    obj = parse_relocatable(_object(source, LINUX, opt))
    undefined = {symbol.name for symbol in obj.symbols
                 if symbol.name and symbol.section_index == SHN_UNDEF}
    assert undefined == set(NAMES)
    referenced = {obj.symbols[relocation.symbol_index].name
                  for section in obj.sections for relocation in section.relocations}
    assert set(NAMES) <= referenced


def test_address_tables_keep_the_source_name():
    source = "\n".join(f"int {name}(int);" for name in NAMES) + (
        "\nint (*table[])(int) = {" + ", ".join(NAMES) + "};\n")
    obj = parse_relocatable(_object(source, LINUX))
    assert {obj.symbols[relocation.symbol_index].name for section in obj.sections
            for relocation in section.relocations} == set(NAMES)


def test_windows_objects_keep_the_source_name():
    """Unwind data finds each function by its assembly name."""
    source = "int helper(int);\n" + "\n".join(
        f"int {name}(int a) {{ return helper(a) + {i}; }}" for i, name in enumerate(NAMES))
    symbols = {symbol.name: symbol.section for symbol in parse_object(_object(source, WINDOWS)).symbols}
    assert all(symbols[name] > 0 for name in NAMES)


def test_names_survive_the_assembly_spelling():
    spelled = [assembly_symbol_name(name) for name in NAMES + ["main", "sym_eq"]]
    assert len(set(spelled)) == len(spelled)
    assert [object_symbol_name(name) for name in spelled] == NAMES + ["main", "sym_eq"]
    assert not {name.lower() for name in spelled} & _RESERVED_NAMES
