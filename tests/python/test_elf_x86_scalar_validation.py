"""Exact packed validation uses scalar loads only within an admitted span."""
import struct
from types import SimpleNamespace

import pytest

from pcc.backend import elf_x86_64 as elf


def _make(rows):
    packed = b"prefix!!" + b"".join(
        struct.pack("<QQq", off, sym << 32 | kind, addend)
        for off, sym, kind, addend in rows
    ) + b"suffix"
    candidate = [None]
    relocations = elf._PackedElfRelocations(
        packed, 8, len(rows) * 24, _classification_candidate=candidate
    )
    section = elf.ElfSection(
        ".text", elf.SHT_PROGBITS, elf.SHF_ALLOC | elf.SHF_EXECINSTR,
        8, bytes(32), relocations=relocations,
    )
    obj = elf.ElfObject.__new__(elf.ElfObject)
    object.__setattr__(obj, "sections", (section,))
    object.__setattr__(obj, "symbols", (
        elf.ElfSymbol.null(),
        elf.ElfSymbol("_start", 1, 0, 32, elf.STB_GLOBAL, elf.STT_FUNC),
    ))
    object.__setattr__(obj, "machine", elf.EM_X86_64)
    return obj, candidate, packed


@pytest.fixture
def model_words(monkeypatch):
    loads = []
    data_offset = 37

    def constant(name):
        assert name == "object.bytes.data_offset"
        return data_offset

    def load(payload, cursor, fmt):
        relative = cursor - data_offset
        size = struct.calcsize(fmt)
        assert type(payload) is bytes and 0 <= relative <= len(payload) - size
        loads.append((relative, size))
        return struct.unpack_from(fmt, payload, relative)[0]

    monkeypatch.setattr(elf, "_NATIVE_RELA_WORDS", True)
    monkeypatch.setattr(elf, "sys", SimpleNamespace(byteorder="little"))
    monkeypatch.setattr(elf, "abi_constant", constant)
    monkeypatch.setattr(elf, "load_i64", lambda p, c: load(p, c, "<q"), raising=False)
    monkeypatch.setattr(elf, "load_i32", lambda p, c: load(p, c, "<i"), raising=False)
    return loads


@pytest.mark.parametrize("got", [False, True])
def test_exact_rows_validate_without_reading_unused_addend(model_words, got):
    rows = [(0, 1, elf.R_X86_64_64, -1),
            (8, 1, elf.R_X86_64_GOTPCREL if got else elf.R_X86_64_PC32, -4),
            (32, 0, elf.R_X86_64_NONE, 0)]
    obj, candidate, _ = _make(rows)
    elf._validate_object(obj)
    assert candidate[0] is (not got)
    assert model_words == [(8 + 24 * i + offset, size)
                           for i in range(len(rows))
                           for offset, size in ((0, 8), (8, 4), (12, 4))]


@pytest.mark.parametrize("rows", [
    [(0, 1, elf.R_X86_64_64, -(1 << 63))],
    [(24, 1, elf.R_X86_64_64, (1 << 63) - 1)],
    [(32, 0, elf.R_X86_64_NONE, 0)],
    [(32, 1, elf.R_X86_64_64, 0)],
    [((1 << 63), 1, elf.R_X86_64_64, 0)],
])
def test_native_model_agrees_with_ordinary_validation(model_words, monkeypatch, rows):
    def outcome():
        obj, candidate, _ = _make(rows)
        try:
            elf._validate_object(obj)
        except elf.ElfError as exc:
            return type(exc), str(exc), candidate[0]
        return "ok", candidate[0]

    scalar = outcome()
    monkeypatch.setattr(elf, "_NATIVE_RELA_WORDS", False)
    ordinary = outcome()
    assert scalar == ordinary


def test_custom_width_callback_preserves_original_decoder(model_words, monkeypatch):
    original = elf._relocation_width
    calls = []
    def width(kind, machine):
        calls.append((kind, machine))
        return original(kind, machine)
    monkeypatch.setattr(elf, "_relocation_width", width)
    obj, candidate, _ = _make([(0, 1, elf.R_X86_64_64, 0)])
    elf._validate_object(obj)
    assert candidate == [True]
    assert calls == [(elf.R_X86_64_64, elf.EM_X86_64)]
    assert model_words == []


@pytest.mark.parametrize("rows", [
    [(0, 1, elf.R_X86_64_64, -(1 << 63)),
     (8, 1, elf.R_X86_64_PC32, (1 << 63) - 1)],
    [((1 << 63), 1, elf.R_X86_64_NONE, 0)],
])
def test_packed_application_avoids_unpack_tuple(model_words, rows):
    obj, _, _ = _make(rows)
    relocations = obj.sections[0].relocations
    assert list(elf._x86_packed_application_rows(relocations)) == rows
    assert model_words == [(8 + 24 * i + offset, size)
                           for i in range(len(rows))
                           for offset, size in ((0, 8), (8, 4), (12, 4), (16, 8))]
