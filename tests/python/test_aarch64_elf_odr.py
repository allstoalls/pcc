"""AArch64 ELF definition identity across separate and partially linked inputs."""

import platform
import subprocess
import sys

import pytest

from pcc.backend import elf_x86_64 as elf
from pcc.backend.arm64_elf_driver import assemble_file
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.relocatable_merge import merge_elf_objects
from pcc.backend.self_backend_aarch64_linux import emit_aarch64_linux_asm


TARGET = "aarch64-unknown-linux-gnu"
NATIVE = sys.platform == "linux" and platform.machine().lower() in ("arm64", "aarch64")


def _unit(side, value, weak):
    linkage = "weak_odr" if weak else ""
    return f'''target triple = "{TARGET}"
@key = {linkage} constant i32 {value}
@stored_{side} = global ptr @key
define {linkage} i32 @pick() {{
entry:
 ret i32 {value}
}}
define ptr @address_{side}() {{
entry:
 ret ptr @pick
}}
define i32 @call_{side}() {{
entry:
 %n = call i32 @pick()
 ret i32 %n
}}
define ptr @object_{side}() {{
entry:
 ret ptr @key
}}
define ptr @load_{side}() {{
entry:
 %p = load ptr, ptr @stored_{side}
 ret ptr %p
}}
'''


def _start(expected):
    return assemble_file(f""".section __TEXT,__text,regular,pure_instructions
.p2align 2
.globl _start
_start:
  bl address_a
  mov x19, x0
  bl address_b
  cmp x0, x19
  b.ne L_failed
  blr x19
  cmp w0, #{expected}
  b.ne L_failed
  bl call_a
  cmp w0, #{expected}
  b.ne L_failed
  bl call_b
  cmp w0, #{expected}
  b.ne L_failed
  bl object_a
  mov x19, x0
  bl object_b
  cmp x0, x19
  b.ne L_failed
  bl load_a
  cmp x0, x19
  b.ne L_failed
  bl load_b
  cmp x0, x19
  b.ne L_failed
  ldr w0, [x19]
  cmp w0, #{expected}
  b.ne L_failed
  mov x0, #0
  b L_exit
L_failed:
  mov x0, #1
L_exit:
  mov x8, #93
  svc #0
  brk #0
""")


def _object(source, route):
    if route == "object":
        return elf.parse_relocatable(emit_owned_object(source, TARGET))
    asm = emit_aarch64_linux_asm(source)
    return elf.parse_relocatable(elf.emit_relocatable(assemble_file(asm)))


@pytest.mark.parametrize("route", ["text", "object"])
def test_arm64_weak_references_stay_symbolic_in_the_defining_unit(route):
    obj = _object(_unit("a", 7, True), route)
    assert obj.machine == elf.EM_AARCH64
    symbols = {s.name: s for s in obj.symbols if s.section_index}
    assert (symbols["pick"].binding, symbols["pick"].type) == (elf.STB_WEAK, elf.STT_FUNC)
    assert (symbols["key"].binding, symbols["key"].type) == (elf.STB_WEAK, elf.STT_OBJECT)
    assert symbols["call_a"].binding == elf.STB_GLOBAL
    relocations = {(section.name, obj.symbols[r.symbol_index].name, r.type)
                   for section in obj.sections for r in section.relocations}
    assert (".text", "pick", 283) in relocations  # R_AARCH64_CALL26
    assert (".data", "key", 257) in relocations  # R_AARCH64_ABS64


def _executable(route, reverse, override, partial):
    objects = [_object(_unit("a", 7, True), route),
               _object(_unit("b", 11 if override else 7, not override), route)]
    if reverse:
        objects.reverse()
    if partial:
        objects = [merge_elf_objects(objects)]
    return elf.link_static_executable([_start(11 if override else 7), *objects])


@pytest.mark.parametrize("route", ["text", "object"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("override", [False, True])
@pytest.mark.parametrize("partial", [False, True])
def test_arm64_definition_identity(route, reverse, override, partial):
    payload = _executable(route, reverse, override, partial)
    assert payload[:4] == b"\x7fELF"
    assert int.from_bytes(payload[18:20], "little") == elf.EM_AARCH64


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if NATIVE else "requires native Linux AArch64 execution")
@pytest.mark.parametrize("route", ["text", "object"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("override", [False, True])
@pytest.mark.parametrize("partial", [False, True])
def test_native_arm64_definition_identity(tmp_path, route, reverse, override, partial):
    path = tmp_path / "identity"
    path.write_bytes(_executable(route, reverse, override, partial))
    path.chmod(0o755)
    result = subprocess.run([str(path)], capture_output=True, timeout=10)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")


@pytest.mark.parametrize(("segment", "section"), [("__TEXT", ".rodata"), ("__DATA", ".data.rel.ro")])
def test_hidden_constant_keeps_weak_binding(segment, section):
    from pcc.backend.arm64_elf_driver import from_sections
    from pcc.backend.macho_obj import Section, TextSymbol

    symbol = TextSymbol("key", 0, private_external=True, weak_definition=True)
    unit = Section("__const", segment, b"\x07\0\0\0", symbols=(symbol,))
    obj = elf.parse_relocatable(elf.emit_relocatable(from_sections([unit])))
    key = next(s for s in obj.symbols if s.name == "key")
    assert (key.binding, key.type, key.visibility) == (elf.STB_WEAK, elf.STT_OBJECT, elf.STV_HIDDEN)
    assert obj.sections[key.section_index - 1].name == section


@pytest.mark.parametrize("partial", [False, True])
def test_arm64_duplicate_strong_definitions_are_errors(partial):
    objects = [_object(_unit(side, 7, False), "object") for side in ("a", "b")]
    with pytest.raises(elf.ElfError, match="duplicate strong definition"):
        if partial:
            merge_elf_objects(objects)
        else:
            elf.link_static_executable([_start(7), *objects])
