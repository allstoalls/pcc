"""Bounded scalar const ODR storage; not yet a complete integral_constant."""
import subprocess

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend import elf_x86_64 as elf
from pcc.backend.definition_linkage import checked_external_odr_data
from pcc.backend.self_backend_indexed_codec import decode_indexed_module_file, encode_indexed_module_file
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_asm
from pcc.backend.self_backend_x86_64_linux import emit_x86_64_linux_asm
from pcc.backend.x86_64_asm_driver import assemble_file
from pcc.frontends.c.codegen.c_codegen import CCodeGenerator
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.evaluator.c_evaluator import _raise_if_duplicate_external_definitions
from pcc.frontends.c.parse import make_c_parser
from pcc.ir.direct_indexed_kernel import build_direct_indexed_module

TARGET = "x86_64-unknown-linux-gnu"


def _module(source, target=TARGET, marked=0):
    ast = make_c_parser().parse(source)
    ast.ext[marked].definition_linkage = "external_odr_data"
    generator = CCodeGenerator()
    generator.set_target_text(target, "")
    generator.generate_code(ast)
    return generator


def test_const_ast_marker_text_direct_indexed_and_elf(tmp_path):
    gen = _module("const int value=7; const int *addr(void) {return &value;}")
    assert ("weak object", "value", "value") in gen.external_definitions()
    definitions = [d for d in gen.external_definitions() if d[0] == "weak object"]
    _raise_if_duplicate_external_definitions([("a", None, None, definitions),
                                             ("b", None, None, definitions)])
    assert gen.module.globals["value"].global_constant
    assert gen.module.globals["value"].linkage == "weak_odr"
    for i, parsed in enumerate((parse_self_backend_module(str(gen.module)),
                                build_direct_indexed_module(gen.module))):
        for f in parsed.functions:
            get_indexed_function_kernel(f)
        path = tmp_path / str(i)
        encode_indexed_module_file(str(path), parsed)
        restored = decode_indexed_module_file(str(path))
        value = next(g for g in restored.globals_ if g.name == "value")
        assert checked_external_odr_data(value, TARGET)
        assert value.initializer == "7"
    obj = assemble_file(emit_x86_64_linux_asm(str(gen.module)))
    sym = next(s for s in obj.symbols if s.name == "value")
    assert (sym.binding, sym.type, sym.size) == (elf.STB_WEAK, elf.STT_OBJECT, 4)
    sec = obj.sections[sym.section_index - 1]
    assert not sec.flags & elf.SHF_WRITE
    assert sec.data[sym.value:sym.value + 4] == b"\x07\x00\x00\x00"


@pytest.mark.parametrize("source", ["static const int value=7;",
    "extern const int value;", "const int value;",
    "const int value[1];",
    "const volatile int value=7;"])
def test_ast_marker_is_fail_closed(source):
    with pytest.raises(CodegenError, match="external_odr data"):
        _module(source)


@pytest.mark.parametrize("source,data", [
    ("int value=7;", b"\x07\0\0\0"), ("int value[2]={7};", b"\x07" + bytes(7)),
    ("int *value=0;", bytes(8)), ("double value=0;", bytes(8)),
    ("struct pair { int key; const char *name; }; struct pair value={0};", bytes(16)),
    ("union either { int key; char text[8]; }; union either value={0};", bytes(8))])
def test_an_object_that_code_writes_is_weak_and_writable(source, data):
    module = str(_module(source, marked=source.count("}; ")).module)
    assert ".weak_definition _value" in emit_aarch64_darwin_asm(
        module.replace(TARGET, "arm64-apple-darwin"))
    obj = assemble_file(emit_x86_64_linux_asm(module))
    symbol = next(s for s in obj.symbols if s.name == "value")
    section = obj.sections[symbol.section_index - 1]
    assert (symbol.binding, symbol.type, symbol.size) == (elf.STB_WEAK, elf.STT_OBJECT, len(data))
    assert section.flags & elf.SHF_WRITE
    assert section.data[symbol.value:symbol.value + len(data)] == data


def test_const_structure_is_a_weak_object_on_elf_and_darwin():
    source = """struct pair { int key; const char *name; };
const struct pair value = {7, "seven"};
const int *addr(void) { return &value.key; }
"""
    obj = assemble_file(emit_x86_64_linux_asm(str(_module(source, marked=1).module)))
    symbol = next(s for s in obj.symbols if s.name == "value")
    assert (symbol.binding, symbol.type, symbol.size) == (elf.STB_WEAK, elf.STT_OBJECT, 16)
    module = _module(source, "arm64-apple-darwin", marked=1).module
    assert module.globals["value"].linkage == "weak_odr"
    assert ".weak_definition _value" in emit_aarch64_darwin_asm(str(module))


def test_const_array_is_a_weak_object_on_elf_and_darwin():
    source = "const short value[2][2] = {{1, 2}, {3, 4}};\nconst short *addr(void) { return value[1]; }\n"
    obj = assemble_file(emit_x86_64_linux_asm(str(_module(source, marked=0).module)))
    symbol = next(s for s in obj.symbols if s.name == "value")
    assert (symbol.binding, symbol.type, symbol.size) == (elf.STB_WEAK, elf.STT_OBJECT, 8)
    section = obj.sections[symbol.section_index - 1]
    assert section.data[symbol.value:symbol.value + 8] == b"\1\0\2\0\3\0\4\0"
    module = _module(source, "arm64-apple-darwin", marked=0).module
    assert module.globals["value"].linkage == "weak_odr"
    assert ".weak_definition _value" in emit_aarch64_darwin_asm(str(module))


@pytest.mark.parametrize("target", ["x86_64-pc-windows-msvc", "wasm64-unknown-unknown"])
def test_every_program_target_has_the_linkage(target):
    assert _module("const int value=7;", target, marked=0).module.globals["value"].linkage == "weak_odr"


def test_a_gnu_weak_object_is_a_weak_symbol_without_the_one_definition_rule():
    text = emit_x86_64_linux_asm(f'target triple = "{TARGET}"\n@value = weak global i32 7\n')
    assert ".weak value\n" in text and "value:\n  .long 7\n" in text


@pytest.mark.parametrize("body", [
    "weak_odr constant i32 poison", "weak_odr constant i32 4294967296",
    'weak_odr constant i32 7, section "foo"',
    "internal weak_odr constant i32 7", "external weak_odr constant i32 7",
    "linkonce_odr constant i32 7", "weak_odr constant i32 7, align 2"])
def test_ir_invalid_shape_not_silently_strong(body):
    with pytest.raises(BackendUnavailable, match="external_odr data"):
        emit_x86_64_linux_asm(f'target triple = "{TARGET}"\n@value = {body}\n')


@pytest.mark.parametrize("source,data", [
    ("const float value=7;", b"\0\0\xe0\x40"), ("const double value=7;", bytes(6) + b"\x1c\x40"),
    ("char *const value=0;", bytes(8))])
def test_a_constant_number_or_pointer_is_weak(source, data):
    obj = assemble_file(emit_x86_64_linux_asm(str(_module(source).module)))
    symbol = next(s for s in obj.symbols if s.name == "value")
    assert (symbol.binding, symbol.type, symbol.size) == (elf.STB_WEAK, elf.STT_OBJECT, len(data))
    section = obj.sections[symbol.section_index - 1]
    # A pointer can need a relocation, so it is not in read-only data.
    assert bool(section.flags & elf.SHF_WRITE) == ("*" in source)
    assert section.data[symbol.value:symbol.value + len(data)] == data


def test_a_definition_can_have_a_stricter_alignment():
    text = f'target triple = "{TARGET}"\n@value = weak_odr constant i32 7, align 32\n'
    assert ".p2align 5" in emit_x86_64_linux_asm(text)


def _tu(suffix, linkage="weak_odr"):
    return f'''target triple = "{TARGET}"
@value = {linkage} constant i32 7
@distinct = weak_odr constant i32 8
@stored_{suffix} = global ptr @value
define ptr @addr_{suffix}() {{
entry:
 ret ptr @value
}}
define ptr @other_{suffix}() {{
entry:
 ret ptr @distinct
}}
define ptr @load_{suffix}() {{
entry:
 %p = load ptr, ptr @stored_{suffix}
 ret ptr %p
}}
'''


def _entry():
    return assemble_file('''.intel_syntax noprefix
.text
.globl _start
.type _start, @function
_start:
 call addr_a
 mov rbx, rax
 call addr_b
 cmp rax, rbx
 jne failed
 cmp dword ptr [rbx], 7
 jne failed
 call load_a
 cmp rax, rbx
 jne failed
 call load_b
 cmp rax, rbx
 jne failed
 call other_a
 cmp rax, rbx
 je failed
 mov rbx, rax
 call other_b
 cmp rax, rbx
 jne failed
 cmp dword ptr [rbx], 8
 jne failed
 xor edi, edi
 jmp done
failed:
 mov edi, 1
done:
 mov eax, 60
 syscall
''')


@pytest.mark.integration
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("merged", [False, True])
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_owned_two_tu_address_identity_and_initializer_relocation(tmp_path, reverse, merged):
    from pcc.backend.relocatable_merge import merge_elf_objects
    objs = [assemble_file(emit_x86_64_linux_asm(_tu(s))) for s in ("a", "b")]
    if reverse:
        objs.reverse()
    if merged:
        objs = [merge_elf_objects(objs)]
    path = tmp_path / "a.out"
    path.write_bytes(elf.link_static_executable([_entry()] + objs))
    path.chmod(0o755)
    result = subprocess.run([str(path)], capture_output=True, timeout=10)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")


def test_strong_object_duplicates_still_rejected():
    objs = [assemble_file(emit_x86_64_linux_asm(_tu(s, ""))) for s in ("a", "b")]
    with pytest.raises(elf.ElfError, match="duplicate strong definition of 'value'"):
        elf.link_static_executable([_entry()] + objs)
