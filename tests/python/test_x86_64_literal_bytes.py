"""LLVM LangRef constant c-strings in streamed ELF and COFF initializers."""
from __future__ import annotations

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend import self_backend_x86_64_linux as x86
from pcc.backend import self_backend_x86_64_linux_data as data
from pcc.backend import target_objects
from pcc.backend.self_backend_parse import (
    decode_llvm_c_string, parse_self_backend_module, split_top_level,
)
from pcc.backend.x86_64_asm_driver import X86EncodeError, X86ModuleBuilder


def _literal(blob):
    return 'c"' + "".join(f"\\{byte:02X}" for byte in blob) + '"'


def _source(triple, size):
    first = bytes(i & 255 for i in range(size))
    second = first[::-1]
    ty = f"[{size} x i8]"
    pair = f"[2 x {ty}]"
    aggregate = "{ i8, " + pair + ", ptr, i16 }"
    return f'''
target triple = "{triple}"
@before = constant i32 107
@items = global {aggregate} {{ i8 9, {pair} [{ty} {_literal(first)}, {ty} {_literal(second)}], ptr @before, i16 77 }}, align 16
@raw = constant {ty} {_literal(first)}, align 32
@after = global ptr @items
define i32 @read_back() {{
entry:
  %p = getelementptr i8, ptr @raw, i64 {size - 1}
  %x = load i8, ptr %p
  %y = zext i8 %x to i32
  ret i32 %y
}}
''', first, second


def _text_object(source, triple):
    plans = []
    text = target_objects.emit_indexed_assembly(
        parse_self_backend_module(source), stack_map_plans_out=plans,
    )
    assert ".byte " in text
    return target_objects.encode_assembly_object(text, triple, stack_map_plans=plans)


@pytest.mark.parametrize("triple", ["x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
@pytest.mark.parametrize("size", [63, 64, 65, 256, 1024])
def test_literal_runs_match_assembly_object_and_relocations(monkeypatch, triple, size):
    source, first, second = _source(triple, size)
    expected = _text_object(source, triple)
    observed = []
    original = X86ModuleBuilder.append_literal_bytes

    def record(self, raw):
        observed.append(raw)
        original(self, raw)

    def reject_text(raw):
        pytest.fail(f"rendered {len(raw)} literal bytes as decimal assembly")

    monkeypatch.setattr(X86ModuleBuilder, "append_literal_bytes", record)
    if size >= 64:
        monkeypatch.setattr(data, "emit_byte_data", reject_text)
    stream = target_objects.emit_x86_64_streamed_module(parse_self_backend_module(source))
    assert observed == ([first, second, first] if size >= 64 else [])
    assert stream.encode_object() == expected
    assert first + second in expected


def test_custom_builder_still_observes_assembly_lines():
    source = _source("x86_64-unknown-linux-gnu", 65)[0]
    seen = []

    class Observer(X86ModuleBuilder):
        def append_lines(self, lines):
            seen.extend(lines)
            super().append_lines(lines)

        def append_literal_bytes(self, data):
            pytest.fail("custom builder was bypassed")

    x86._emit_x86_64_module(source, stack_map_plans_out=[], builder=Observer())
    assert len([line for line in seen if line.lstrip().startswith(".byte ")]) == 16


def test_malformed_late_initializer_cannot_publish_earlier_data():
    source = _source("x86_64-unknown-linux-gnu", 64)[0]
    source += '@bad = constant [65 x i8] ' + _literal(bytes(64)) + "\n"
    builder = X86ModuleBuilder()
    with pytest.raises(BackendUnavailable, match="expected 65 bytes.*bad.*got 64"):
        x86._emit_x86_64_module(source, stack_map_plans_out=[], builder=builder)
    assert not builder.sections and not builder.labels


def test_literal_requires_a_file_backed_section():
    builder = X86ModuleBuilder()
    with pytest.raises(X86EncodeError, match="outside"):
        builder.append_literal_bytes(b"x")
    builder.append_lines([".intel_syntax noprefix", '.section .tbss,"awT",@nobits'])
    with pytest.raises(X86EncodeError, match="NOBITS"):
        builder.append_literal_bytes(b"x")
    assert builder.current.size == 0


@pytest.mark.parametrize("suffix", ['"', r'\",still inside"', r'\\", end', ''])
def test_long_quoted_fields_keep_escaped_quotes_and_delimiters(suffix):
    class Scalar(str):
        def find(self, *args):
            pytest.fail("quoted string subclass went through search")

    source = 'i8 1, c"' + 'a, []{} ()<>' * 20 + suffix + ', i32 2'
    assert split_top_level(source) == split_top_level(Scalar(source))


def test_noncanonical_and_malformed_strings_keep_scalar_decoding():
    assert decode_llvm_c_string(r'c"\00\7F\ff\ab"') == b"\0\x7f\xff\xab"
    assert decode_llvm_c_string(r'c"\00\GA\ 0\FF"') == b"\0GA 0\xff"
    assert decode_llvm_c_string(r'c"abc\41\\\22\00"') == b'abcA\\"\0'
    with pytest.raises(BackendUnavailable, match="truncated LLVM string escape"):
        decode_llvm_c_string('c"\\00\\01\\ff\\ab\\"')
