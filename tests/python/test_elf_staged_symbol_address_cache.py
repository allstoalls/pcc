"""The owned x86 linker resolves a staged symbol at its first use only."""
from dataclasses import replace

import pytest

from pcc.backend import elf_x86_64 as elf
from pcc.backend.owned_elf_inputs import ElfInputStore
from tests.python.test_elf_x86_packed_classification import TARGET, _fixture, _outcome


def _staged(tmp_path, rows):
    objects, _, _ = _fixture()
    section = replace(objects[0].sections[0], data=bytes(256),
                      relocations=tuple(elf.ElfRelocation(*row) for row in rows))
    objects[0] = replace(objects[0], sections=(section, *objects[0].sections[1:]))
    store = ElfInputStore(TARGET)
    staged = []
    for index, obj in enumerate(objects):
        path = tmp_path / f"{index}.o"
        path.write_bytes(elf.emit_relocatable(obj))
        staged.append(store.stage(str(path)))
    return staged, store


def _link(objects, store):
    result = _outcome(elf._link_static_executable_image, objects, _input_store=store)
    store.verify()
    return result


def test_repeated_staged_symbols_keep_exact_image_and_resolve_once(tmp_path, monkeypatch):
    # Local, absolute, weak-zero, and external definitions; repeats cross rows.
    indices = [1, 3, 4, 6] * 6
    rows = tuple((i*8, symbol, elf.R_X86_64_64, i) for i, symbol in enumerate(indices))
    objects, store = _staged(tmp_path, rows)
    original = elf._symbol_identity
    calls = []
    def counted(objects, definitions, object_index, symbol_index):
        calls.append((object_index, symbol_index))
        return original(objects, definitions, object_index, symbol_index)
    monkeypatch.setattr(elf, "_symbol_identity", counted)
    with monkeypatch.context() as control:
        control.setattr(elf, "_staged_symbol_address_cache", lambda *args: [])
        expected = _link(objects, store)
    baseline_calls = len(calls)
    calls.clear()
    assert _link(objects, store) == expected
    assert expected[0] == "image"
    assert baseline_calls - len(calls) == len(indices) - len(set(indices))


@pytest.mark.parametrize("overflow_index", [0, 10, 23])
def test_first_relocation_error_matches_unmodified_resolution(tmp_path, monkeypatch, overflow_index):
    rows = tuple((i*8, 3, elf.R_X86_64_32 if i == overflow_index else elf.R_X86_64_64,
                  1 << 40 if i == overflow_index else i) for i in range(24))
    objects, store = _staged(tmp_path, rows)
    with monkeypatch.context() as control:
        control.setattr(elf, "_staged_symbol_address_cache", lambda *args: [])
        expected = _link(objects, store)
    assert expected[0] != "image"
    assert _link(objects, store) == expected


def test_staged_non_got_section_reuses_validation_proof(tmp_path, monkeypatch):
    rows = tuple((i*8, 3, elf.R_X86_64_64, i) for i in range(24))
    objects, store = _staged(tmp_path, rows)
    assert store.sources[0].classification_proof.section_bits[0] is True
    with monkeypatch.context() as control:
        control.setattr(elf, "_staged_classification_is_empty", lambda *args: False)
        expected = _link(objects, store)
    def unexpected(*args):
        raise AssertionError("identical validated no-GOT section was classified again")
    monkeypatch.setattr(elf, "_x86_packed_classification_rows", unexpected)
    assert _link(objects, store) == expected and expected[0] == "image"


def test_got_section_cannot_reuse_no_got_proof(tmp_path, monkeypatch):
    rows = tuple((i*8, 3, elf.R_X86_64_GOTPCREL, -4) for i in range(24))
    objects, store = _staged(tmp_path, rows)
    assert store.sources[0].classification_proof.section_bits[0] is False
    original = elf._x86_packed_classification_rows
    calls = []
    def counted(rows):
        calls.append(len(rows))
        return original(rows)
    monkeypatch.setattr(elf, "_x86_packed_classification_rows", counted)
    assert _link(objects, store)[0] == "image"
    assert calls == [24]
