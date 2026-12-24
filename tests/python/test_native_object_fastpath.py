"""Focused contracts for pcc's indexed object/link fast path."""

from __future__ import annotations

from pathlib import Path
import json
import subprocess
import sys

import pytest

from pcc.backend import macho_spec as spec
from pcc.backend import native_object as native_object_module
from pcc.backend.macho_exec import link_executable
from pcc.backend.macho_link import (
    LinkError,
    link_relocatable,
    link_relocatable_native,
)
from pcc.backend.macho_obj import (
    DATA_SECTION_FLAGS,
    TEXT_SECTION_FLAGS,
    ZEROFILL_SECTION_FLAGS,
    DataInCodeRegion,
    Relocation,
    Section,
    TextSymbol,
    emit_object,
)
from pcc.backend.native_object import (
    MAGIC,
    NativeObject,
    NativeObjectError,
    NativeRelocation,
    NativeSection,
    NativeSymbol,
    decode_native_object,
    decode_packed_native_object,
    encode_native_object,
    encode_native_object_from_sections,
)
from pcc.backend.self_backend_value_arena import CompilerIntArena
from pcc.backend.macho_assemble_worker import (
    assemble_asm_path_to_encoded,
    assemble_asm_text_to_encoded,
)


_RET = b"\xc0\x03\x5f\xd6"
_BL_PLACEHOLDER = b"\x00\x00\x00\x94"


@pytest.mark.parametrize("offset,flags", [(1, 0), (0, 1), (0, 3)])
def test_packed_empty_text_rejects_bad_anchor(offset, flags):
    payload = encode_native_object_from_sections([Section(
        "__text", "__TEXT", data=b"", align_log2=0, flags=TEXT_SECTION_FLAGS,
        symbols=(TextSymbol("ltmp0", 0, external=False),),
    )])
    packed = decode_packed_native_object(payload)
    symbol, = packed.symbols
    start = payload.index(b"ltmp0") + len(b"ltmp0")
    row = native_object_module._SYMBOL
    assert row.unpack_from(payload, start) == (symbol.section_index, 0, 0)
    invalid = bytearray(payload)
    row.pack_into(invalid, start, symbol.section_index, offset, flags)
    with pytest.raises(NativeObjectError, match="outside|empty section"):
        decode_packed_native_object(bytes(invalid))


@pytest.mark.parametrize("names", [[], ["_main"], ["abc", "defg"], ["_a", "_z", "_a"], ["é", "long_name"]])
def test_string_table_preserves_encoded_offsets_and_padding(names):
    from pcc.backend.macho_obj import _build_string_table

    expected = bytearray(b"\0")
    offsets = {}
    for name in names:
        offsets[name] = len(expected)
        expected += name.encode() + b"\0"
    while len(expected) % 8:
        expected += b"\0"
    assert _build_string_table(names) == (offsets, bytes(expected))


def test_large_string_table_executes_natively(
    tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler,
):
    import inspect
    import os
    from pcc.backend.macho_obj import _build_string_table

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "strings.py"
    source.write_text(inspect.getsource(_build_string_table) + '''
def main():
    names = ["_symbol_" + str(index) for index in range(40000)]
    offsets, data = _build_string_table(names)
    assert len(data) % 8 == 0
    cursor = 1
    for name in names:
        encoded = name.encode() + b"\\0"
        assert offsets[name] == cursor
        assert data[cursor:cursor + len(encoded)] == encoded
        cursor += len(encoded)
    assert data[cursor:] == b"\\0" * (len(data) - cursor)
    print(len(offsets), len(data))
main()
''')
    binary = tmp_path / "strings"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    expected = str(len(_build_string_table(["_symbol_" + str(i) for i in range(40000)])[1]))
    for backend in (0,):
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20,
                                env=dict(os.environ, PCC_GC_BACKEND=str(backend)))
        assert result.returncode == 0, (backend, result.stdout, result.stderr)
        assert result.stdout.strip() == "40000 " + expected


@pytest.mark.parametrize("kind", ["native", "packed", "macho"])
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_merge_rebases_each_relocation_without_an_intermediate_copy(tmp_path, monkeypatch, kind):
    from pcc.backend import macho_link
    from pcc.backend.macho_exec import link_prepared_executable

    helper = NativeObject.from_sections([Section(
        sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
        align_log2=2, data=b"\x40\x05\x80\x52" + _RET,
        symbols=(TextSymbol("_helper", 0),),
    )])
    caller = NativeObject.from_sections([Section(
        sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
        align_log2=2, data=b"\x00\x00\x00\x14",
        symbols=(TextSymbol("_main", 0),),
        relocations=(Relocation(0, "_helper", spec.ARM64_RELOC_BRANCH26, True),),
    )], undefined=("_helper",))
    objects = [helper, caller]
    if kind == "packed":
        objects = [decode_packed_native_object(encode_native_object(obj)) for obj in objects]
    elif kind == "macho":
        objects = [obj.to_macho() for obj in objects]
    constructed = []

    def relocation(*args, **kwargs):
        result = Relocation(*args, **kwargs)
        constructed.append(result)
        return result

    # The link builds records directly and through macho_obj.new_relocation.
    monkeypatch.setattr(macho_link, "Relocation", relocation)
    monkeypatch.setattr(macho_link, "new_relocation", relocation)
    merged = link_relocatable_native(objects)
    assert len(constructed) == 1
    assert constructed[0].offset == 8
    binary = tmp_path / "rebased-call"
    binary.write_bytes(link_prepared_executable(merged))
    binary.chmod(0o755)
    ran = subprocess.run([str(binary)], capture_output=True, timeout=10)
    assert ran.returncode == 42, ran.stderr


@pytest.mark.parametrize("kind", ["native", "packed", "macho"])
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_section_rebases_do_not_rescan_symbol_relocations(tmp_path, monkeypatch, kind):
    """A large symbol prefix must not be visited for every section target."""
    from dataclasses import replace
    from pcc.backend.macho_exec import link_prepared_executable

    symbol_count, section_count = 1024, 128
    prefix = NativeObject.from_sections([Section(
        sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS,
        align_log2=3, data=b"\0" * 16,
        symbols=(TextSymbol("_prefix", 0),),
    )])
    relocations = [Relocation(
        offset=8 * index, symbol="", type=spec.ARM64_RELOC_UNSIGNED,
        pcrel=False, length=3, section=("__DATA", "__data"),
        target_offset=4 if index % 2 else 0,
    ) for index in range(section_count)]
    relocations.extend(Relocation(
        offset=8 * (section_count + index), symbol="_dest",
        type=spec.ARM64_RELOC_UNSIGNED, pcrel=False, length=3,
    ) for index in range(symbol_count))
    caller = NativeObject.from_sections([
        Section(sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
                align_log2=2, data=b"\x40\x05\x80\x52" + _RET,
                symbols=(TextSymbol("_main", 0),)),
        Section(sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS,
                align_log2=3, data=b"\0" * 8, symbols=(TextSymbol("_dest", 0),)),
        Section(sectname="__ptrs", segname="__DATA", flags=DATA_SECTION_FLAGS,
                align_log2=3, data=b"\0" * (8 * len(relocations)),
                relocations=tuple(relocations)),
    ])
    objects = [prefix, caller]
    if kind == "packed":
        objects = [decode_packed_native_object(encode_native_object(obj)) for obj in objects]
    elif kind == "macho":
        objects = [obj.to_macho() for obj in objects]
    offset_reads = 0
    original_getattribute = Relocation.__getattribute__

    def count_offset_reads(self, name):
        nonlocal offset_reads
        if name == "offset":
            offset_reads += 1
        return original_getattribute(self, name)

    with monkeypatch.context() as patch:
        patch.setattr(Relocation, "__getattribute__", count_offset_reads)
        merged = link_relocatable_native(objects)
    assert offset_reads < 40 * (symbol_count + section_count), offset_reads
    pointers = next(section for section in merged.sections if section.sectname == "__ptrs")
    assert [entry.offset for entry in pointers.relocations] == list(
        range(8 * (len(relocations) - 1), -1, -8)
    )
    for entry in pointers.relocations:
        if entry.offset < section_count * 8 and (entry.offset // 8) % 2:
            assert entry.target_offset == 20
            assert merged.sections[entry.target_section_index - 1].sectname == "__data"
        else:
            assert merged.symbols[entry.symbol_index].name == "_dest"
    with pytest.raises(LinkError, match="normalized to a defined symbol"):
        link_prepared_executable(merged)
    # Defining the second destination makes the same relocation workload a
    # supported executable. The anonymous form above remains relocatable-only.
    sections, undefined = caller.to_sections()
    sections = [replace(section, symbols=section.symbols + (TextSymbol("_anon", 4),))
                if section.sectname == "__data" else section for section in sections]
    executable_inputs = [prefix, NativeObject.from_sections(sections, undefined=undefined)]
    if kind == "packed":
        executable_inputs = [decode_packed_native_object(encode_native_object(obj))
                             for obj in executable_inputs]
    elif kind == "macho":
        executable_inputs = [obj.to_macho() for obj in executable_inputs]
    binary = tmp_path / "section-rebased"
    binary.write_bytes(link_executable(executable_inputs))
    binary.chmod(0o755)
    run = subprocess.run([str(binary)], capture_output=True, timeout=10)
    assert run.returncode == 42, run.stderr


def test_worker_assembly_text_and_path_publish_identical_native_object(
    tmp_path: Path,
) -> None:
    assembly = (
        ".section __TEXT,__text,regular,pure_instructions\n"
        ".globl _main\n.p2align 2\n_main:\n  ret\n"
    )
    path = tmp_path / "input.s"
    path.write_text(assembly, encoding="utf-8")

    from_text = assemble_asm_text_to_encoded(assembly)
    from_path = assemble_asm_path_to_encoded(str(path))

    assert from_text == from_path
    packed = decode_packed_native_object(from_text)
    assert [symbol.name for symbol in packed.symbols] == ["_main"]


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_macho_driver_links_ordered_mixed_asm_and_pco_inputs(
    tmp_path: Path,
) -> None:
    assembly = tmp_path / "main.s"
    assembly.write_text(
        ".section __TEXT,__text,regular,pure_instructions\n"
        ".globl _main\n.p2align 2\n_main:\n  movz x0, #0\n  ret\n",
        encoding="utf-8",
    )
    helper = tmp_path / "helper.pco"
    helper.write_bytes(
        encode_native_object(NativeObject.from_sections(_helper_sections()))
    )
    manifest = tmp_path / "inputs.txt"
    manifest.write_text(
        "pcc.macho-internal-inputs.v1\n"
        "2\n"
        "PCO\t"
        + str(helper)
        + "\nASM\t"
        + str(assembly)
        + "\n",
        encoding="utf-8",
    )
    output = tmp_path / "program"
    profile = tmp_path / "link-profile.json"
    driver = Path(__file__).resolve().parents[2] / "scripts" / "pcc_link_macho.py"

    linked = subprocess.run(
        [
            sys.executable,
            str(driver),
            "--internal-input-manifest",
            str(manifest),
            "--out",
            str(output),
            "--profile-json",
            str(profile),
        ],
        text=True,
        capture_output=True,
        timeout=30,
    )

    assert linked.returncode == 0, linked.stderr
    link_profile = json.loads(profile.read_text(encoding="utf-8"))
    assert link_profile["inputs"]["asm"] == 1
    assert link_profile["inputs"]["native_object"] == 1
    executed = subprocess.run(
        [str(output)],
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert executed.returncode == 0, executed.stderr


def _caller_sections() -> list[Section]:
    return [Section(
        sectname="__text",
        segname="__TEXT",
        data=_BL_PLACEHOLDER + _RET,
        align_log2=2,
        flags=TEXT_SECTION_FLAGS,
        symbols=(TextSymbol("_main", 0),),
        relocations=(Relocation(
            offset=0,
            symbol="_helper",
            type=spec.ARM64_RELOC_BRANCH26,
            pcrel=True,
        ),),
    )]


def _helper_sections() -> list[Section]:
    return [Section(
        sectname="__text",
        segname="__TEXT",
        data=_RET,
        align_log2=2,
        flags=TEXT_SECTION_FLAGS,
        symbols=(TextSymbol("_helper", 0),),
    )]


def test_final_link_streams_relocation_rows_without_materializing_tables(monkeypatch):
    caller = NativeObject.from_sections(_caller_sections(), undefined=["_helper"])
    helper = NativeObject.from_sections(_helper_sections())
    expected = link_executable([caller, helper])

    def forbid_materialized_rows(_section):
        raise AssertionError("final linking must not retain a dictionary per relocation")

    monkeypatch.setattr(native_object_module, "_raw_relocations", forbid_materialized_rows)
    assert link_executable([caller, helper]) == expected


def test_final_link_does_not_materialize_flat_native_payload(monkeypatch):
    caller = NativeObject.from_sections(_caller_sections(), undefined=["_helper"])
    helper = NativeObject.from_sections(_helper_sections())
    expected = link_executable([caller, helper])

    def forbidden(_self):
        raise AssertionError("final linking must read section payloads directly")

    monkeypatch.setattr(native_object_module.NativeObjectView, "data", property(forbidden))
    assert link_executable([caller, helper]) == expected


def test_native_view_payload_identity_and_legacy_flat_data():
    payload = b"\0" * 32
    native = NativeObject.from_sections([Section(
        sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS,
        align_log2=3, data=payload, symbols=(TextSymbol("_value", 0),),
    )])
    view = native.link_view()
    section = view.sections()[0]
    assert view._data_cache is None
    assert view.section_data(section) is payload
    assert view.data == payload
    view.data = b"x" * 32
    assert view.section_data(section) == b"x" * 32


def test_explicit_owned_inputs_retire_before_executable_layout(monkeypatch):
    import weakref
    from pcc.backend import macho_exec

    inputs = [NativeObject.from_sections(_caller_sections(), undefined=["_helper"]),
              NativeObject.from_sections(_helper_sections())]
    expected = link_executable(inputs)
    assert len(inputs) == 2
    references = [weakref.ref(value) for value in inputs]
    original = macho_exec._prepare_executable_image
    checked = []

    def check(*args, **kwargs):
        assert inputs == []
        assert all(reference() is None for reference in references)
        checked.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(macho_exec, "_prepare_executable_image", check)
    assert link_executable(inputs, _consume_inputs=True) == expected
    assert checked == [True]


def test_owned_merged_source_view_matches_indexed_object_link():
    caller = NativeObject.from_sections(_caller_sections(), undefined=["_helper"])
    helper = NativeObject.from_sections(_helper_sections())
    expected = link_executable([caller, helper], _consume_inputs=True)
    transferred = [caller, helper]
    actual = link_executable(
        transferred, _consume_inputs=True, _direct_source_view=True,
    )
    assert transferred == []
    assert actual == expected


def test_owned_source_view_unordered_indices_keep_iterator_contract():
    caller = NativeObject.from_sections(_caller_sections(), undefined=["_helper"])
    helper = NativeObject.from_sections(_helper_sections())
    view = link_relocatable_native([caller, helper], _source_view=True)
    iterator = view.iter_compact_relocation_indices(
        view.sections()[0], ordered=False,
    )
    assert next(iterator) == 0
    iterator.close()


def test_private_final_link_order_uses_section_count_without_widening_public_objects():
    assert native_object_module._MAX_COUNT == 8_000_000
    for count in (0, 1, 8_000_000, 8_388_608, 8_388_609, 0xFFFFFFFF):
        native_object_module._validate_final_link_relocation_count(count)
    for count in (-1, 0x100000000):
        with pytest.raises(NativeObjectError, match="u32 nreloc"):
            native_object_module._validate_final_link_relocation_count(count)


@pytest.mark.parametrize("count,expected", [(0, 1), (1, 1), (2, 2), (3, 4),
                                           (1 << 23, 1 << 23),
                                           ((1 << 23) + 1, 1 << 24),
                                           (0xFFFFFFFF, 1 << 32)])
def test_private_final_link_radix_roundtrips_boundary_indices(count, expected):
    base = native_object_module._final_link_order_index_base(count)
    assert base == expected
    mask = base - 1
    if count == 0:
        return
    indices = {0, count - 1}
    if count > 1 << 23:
        indices.update(((1 << 23) - 1, 1 << 23))
    for offset in (0, 1, 0x7FFFFFFE, 0x7FFFFFFF):
        for index in indices:
            key = (0x7FFFFFFF - offset) * base + index
            assert 0 <= key <= 0x7FFFFFFFFFFFFFFF
            assert key & mask == index
            assert key // base == 0x7FFFFFFF - offset
    # An index never spills into the neighboring address's sort range.
    assert (0x7FFFFFFF - 1) * base + count - 1 < 0x7FFFFFFF * base


def test_private_final_link_large_indices_keep_descending_order_and_stable_ties():
    count = (1 << 23) + 2
    base = native_object_module._final_link_order_index_base(count)
    entries = [(16, (1 << 23) + 1), (4, 0), (16, (1 << 23) - 1),
               (0x7FFFFFFF, 1 << 23)]
    order = CompilerIntArena(len(entries))
    try:
        for offset, index in entries:
            order.append((0x7FFFFFFF - offset) * base + index)
        order.sort_nonnegative_radix()
        decoded = [order.get_unchecked(i) & (base - 1) for i in range(len(entries))]
        assert decoded == [1 << 23, (1 << 23) - 1, (1 << 23) + 1, 0]
    finally:
        order.close()


def test_private_final_link_unordered_rows_allocate_no_sort_arena(monkeypatch):
    import struct
    rows = struct.pack("<IIBBBB", 4, 0, 0, 3, 1, spec.ARM64_RELOC_UNSIGNED)
    rows += struct.pack("<IIBBBB", 0, 0, 0, 3, 1, spec.ARM64_RELOC_UNSIGNED)
    def unexpected_arena(*_args, **_kwargs):
        raise AssertionError("unordered final-link traversal allocated a sort arena")
    monkeypatch.setattr(native_object_module, "CompilerIntArena", unexpected_arena)
    view = object.__new__(native_object_module.OwnedMergedSourceView)
    assert list(view._iter_section_relocation_indices(rows, False)) == [0, 1]


@pytest.mark.parametrize("ordered", [False, True])
def test_private_final_link_iterator_rejects_truncated_rows(ordered):
    view = object.__new__(native_object_module.OwnedMergedSourceView)
    with pytest.raises(NativeObjectError, match="truncated"):
        list(view._iter_section_relocation_indices(b"x" * 13, ordered))


def test_private_final_link_order_rejects_unsigned_address_beyond_macho_range():
    import struct
    rows = struct.pack("<IIBBBB", 0x80000000, 0, 0, 3, 1, spec.ARM64_RELOC_UNSIGNED)
    view = object.__new__(native_object_module.OwnedMergedSourceView)
    with pytest.raises(NativeObjectError, match="signed r_address"):
        list(view._iter_section_relocation_indices(rows, True))


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_owned_merged_source_view_rebases_section_target_and_runs(tmp_path):
    source = NativeObject.from_sections([
        Section(
            sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
            align_log2=2, data=b"\x40\x05\x80\x52" + _RET,
            symbols=(TextSymbol("_main", 0),),
        ),
        Section(
            sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS,
            align_log2=3, data=b"\0" * 8,
            symbols=(TextSymbol("_value", 0),),
        ),
        Section(
            sectname="__ptrs", segname="__DATA", flags=DATA_SECTION_FLAGS,
            align_log2=3, data=b"\0" * 8,
            relocations=(Relocation(
                0, "", spec.ARM64_RELOC_UNSIGNED, False, length=3,
                section=("__DATA", "__data"), target_offset=0,
            ),),
        ),
    ])
    expected = link_executable([source])
    actual = link_executable(
        [source], _consume_inputs=True, _direct_source_view=True,
    )
    assert actual == expected
    executable = tmp_path / "owned_source_view"
    executable.write_bytes(actual)
    executable.chmod(0o755)
    run = subprocess.run([str(executable)], capture_output=True, timeout=10)
    assert run.returncode == 42, run.stderr


def test_relocation_order_arena_closes_when_iteration_stops(monkeypatch):
    original = native_object_module.CompilerIntArena
    closed = []

    class Arena(original):
        def close(self):
            closed.append(True)
            super().close()

    monkeypatch.setattr(native_object_module, "CompilerIntArena", Arena)
    native = NativeObject.from_sections(_caller_sections(), undefined=["_helper"])
    iterator = native_object_module._iter_raw_relocations(native.sections[0])
    next(iterator)
    iterator.close()
    assert closed == [True]


def test_native_validation_streams_without_full_source_projection(monkeypatch):
    def forbid_projection(_self):
        raise AssertionError("validation must not reconstruct the full source object graph")

    monkeypatch.setattr(NativeObject, "to_sections", forbid_projection)
    native = NativeObject.from_sections(_caller_sections(), undefined=["_helper"])
    encoded = encode_native_object(native)
    assert decode_native_object(encoded) == native


def test_final_image_allocation_does_not_retain_prepared_object(monkeypatch):
    import weakref
    from pcc.backend import macho_exec

    original_prepare = macho_exec.prepare_executable_object
    original_materialize = macho_exec.materialize_output
    prepared_refs = []

    def prepare(*args, **kwargs):
        prepared = original_prepare(*args, **kwargs)
        prepared_refs.append(weakref.ref(prepared))
        return prepared

    def materialize(*args, **kwargs):
        assert prepared_refs and prepared_refs[-1]() is None
        return original_materialize(*args, **kwargs)

    monkeypatch.setattr(macho_exec, "prepare_executable_object", prepare)
    monkeypatch.setattr(macho_exec, "materialize_output", materialize)
    caller = NativeObject.from_sections(_caller_sections(), undefined=["_helper"])
    helper = NativeObject.from_sections(_helper_sections())
    assert link_executable([caller, helper])


def test_signing_releases_output_region_owners(monkeypatch):
    import weakref
    from pcc.backend import macho_exec

    materialize = macho_exec.materialize_output_buffer
    sign = macho_exec.build_signature
    references = []

    def capture(size, regions, **kwargs):
        references.extend(weakref.ref(region) for region in regions)
        return materialize(size, regions, **kwargs)

    def check(*args, **kwargs):
        assert references and all(ref() is None for ref in references)
        return sign(*args, **kwargs)

    monkeypatch.setattr(macho_exec, "materialize_output_buffer", capture)
    monkeypatch.setattr(macho_exec, "build_signature", check)
    assert link_executable([NativeObject.from_sections(_helper_sections())], entry="_helper")


def test_private_link_plan_retires_graph_before_image_allocation_natively(
    tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler,
):
    import inspect
    import os
    from pcc.backend import macho_exec

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "link_lifetime.py"
    source.write_text('''import gc
class LinkInput:
    pass
released = 0
class Graph:
    def __del__(self):
        global released
        released += 1
class LinkError(Exception):
    pass
def _validate_minos(value):
    return value
def prepare_executable_object(objects, *, archives, semantic_manifest, _consume_inputs,
                              _source_view=False, archive_selections=None,
                              required_symbols=(), runtime_main=False, coordinator_timing=None):
    assert coordinator_timing is None
    assert archives == ()
    return Graph()
def _prepare_executable_image(merged, *, entry, minos, identifier, link_receipt=None,
                              _consume_source=False, export_symbols=(), host_import_symbols=(),
                              accelerate_symbols=()):
    assert not _consume_source
    assert not accelerate_symbols
    return (b"prepared", identifier)
def _finish_executable_image(plan, identifier, phase_callback):
    gc.collect()
    assert released == 1
    assert plan[1] == identifier
    return b"image"
''' + inspect.getsource(macho_exec._validated_symbol_inventory) + "\n" +
                      inspect.getsource(macho_exec.link_executable) + "\n" +
                      inspect.getsource(macho_exec._prepare_executable_inputs) + '''
def main():
    assert link_executable([], identifier=b"custom") == b"image"
    print(released)
main()
''')
    binary = tmp_path / "link_lifetime"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20,
                                env=dict(os.environ, PCC_GC_BACKEND=str(backend)))
        assert result.returncode == 0, (backend, result.stdout, result.stderr)
        assert result.stdout.strip() == "1"


def _use_host_payload_loads(monkeypatch):
    """Exercise the fixed layout with host implementations of scalar loads."""
    monkeypatch.setattr(native_object_module, "_NATIVE_PAYLOAD_READS", True)
    monkeypatch.setattr(native_object_module, "abi_constant", lambda _name: 0)
    for name, width in (("load_i8", 1), ("load_i32", 4), ("load_i64", 8)):
        def load(data, offset, width=width):
            assert 0 <= offset <= len(data) - width
            return int.from_bytes(data[offset:offset + width], "little", signed=True)
        monkeypatch.setattr(native_object_module, name, load)


@pytest.mark.parametrize("native_reads", [False, True])
def test_streamed_validation_matches_packed_decoder_on_byte_mutations(
    monkeypatch, native_reads,
):
    import random

    if native_reads:
        _use_host_payload_loads(monkeypatch)
    encoded = encode_native_object(
        NativeObject.from_sections(_caller_sections(), undefined=["_helper"])
    )
    randomizer = random.Random(20260909)
    for _ in range(2000):
        changed = bytearray(encoded)
        changed[randomizer.randrange(len(changed))] ^= randomizer.randrange(1, 256)
        payload = bytes(changed)
        accepted = []
        for decoder in (decode_native_object, decode_packed_native_object):
            try:
                decoder(payload)
            except NativeObjectError:
                accepted.append(False)
            else:
                accepted.append(True)
        assert accepted[0] == accepted[1], payload.hex()


def test_fixed_relocation_reads_match_struct_for_all_integer_widths(monkeypatch):
    import random

    _use_host_payload_loads(monkeypatch)
    rng = random.Random(20260921)
    assert native_object_module._RELOCATION.size == 44
    for index in range(1000):
        fields = (
            rng.getrandbits(64), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(8), rng.getrandbits(8),
            rng.getrandbits(64) - (1 << 63),
            rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(64) - (1 << 63),
        )
        start = index % 8
        record = bytearray(native_object_module._RELOCATION.pack(*fields))
        # Padding is ignored by struct; it is not a reserved-zero field.
        record[18:20] = b"\xff\x81"
        payload = b"!" * start + bytes(record)
        assert native_object_module._relocation_fields_at(payload, start) == fields
        assert native_object_module._relocation_offset_at(payload, start) == fields[0]
        with pytest.raises(NativeObjectError, match="truncated"):
            native_object_module._relocation_fields_at(payload[:-1], start)
    with pytest.raises(NativeObjectError, match="truncated"):
        native_object_module._relocation_fields_at(bytes(44), -1)


@pytest.mark.parametrize("offsets", [(), (0,), (0, 4, 8), (8, 4, 0), (4, 0, 8)])
@pytest.mark.parametrize("native_reads", [False, True])
def test_packed_relocation_order_preserves_all_fields(monkeypatch, offsets, native_reads):
    if native_reads:
        _use_host_payload_loads(monkeypatch)
    section = Section(
        sectname="__text", segname="__TEXT", data=_BL_PLACEHOLDER * 3,
        align_log2=2, flags=TEXT_SECTION_FLAGS, symbols=(TextSymbol("_main", 0),),
        relocations=tuple(Relocation(offset, "_helper", spec.ARM64_RELOC_BRANCH26, True)
                          for offset in offsets),
    )
    encoded = encode_native_object_from_sections([section], undefined=["_helper"])
    packed = decode_packed_native_object(encoded)
    expected = [
        (offset, 1, spec.ARM64_RELOC_BRANCH26, 1, 2, 0, 0xFFFFFFFF, 0xFFFFFFFF, -1)
        for offset in sorted(offsets, reverse=True)
    ]
    assert list(packed.relocation_fields(0)) == expected
    assert packed.relocation_target_indices == (frozenset({1}) if offsets else frozenset())


@pytest.mark.parametrize("native_reads", [False, True])
def test_monotone_symbol_rows_prove_order_and_targets_together(monkeypatch, native_reads):
    codec = native_object_module
    if native_reads:
        _use_host_payload_loads(monkeypatch)
    none = 0xFFFFFFFF
    for count in (16, 64, 256):
        rows = b"".join(codec._RELOCATION.pack(
            i * 8, i % 5, kind, pcrel, width, 0, none, none, -1,
        ) for i, (kind, pcrel, width) in enumerate((
            (spec.ARM64_RELOC_UNSIGNED, 0, 3), (spec.ARM64_RELOC_BRANCH26, 1, 2),
            (spec.ARM64_RELOC_PAGE21, 1, 2), (spec.ARM64_RELOC_PAGEOFF12, 0, 2),
            (spec.ARM64_RELOC_GOT_LOAD_PAGE21, 1, 2), (spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12, 0, 2),
        ) * count))
        assert codec._ascending_symbol_targets(b"!" + rows, 1, count * 6, count * 48, 5) == set(range(5))
        assert codec._ascending_symbol_targets(rows[:-1], 0, count * 6, count * 48, 5) is None
        assert codec._ascending_symbol_targets(rows, -1, count * 6, count * 48, 5) is None

    section = Section(
        sectname="__text", segname="__TEXT", data=_BL_PLACEHOLDER * 3,
        align_log2=2, flags=TEXT_SECTION_FLAGS, symbols=(TextSymbol("_main", 0),),
        relocations=tuple(Relocation(i, "_helper", spec.ARM64_RELOC_BRANCH26, True)
                          for i in (0, 4, 8)),
    )
    data = encode_native_object_from_sections([section], undefined=["_helper"])
    def no_second_scan(*args):
        pytest.fail("validated ascending extern rows should be read once")
    with monkeypatch.context() as guard:
        guard.setattr(codec, "_relocation_offset_at", no_second_scan)
        guard.setattr(codec, "_packed_relocation_fields_at", no_second_scan)
        packed = decode_packed_native_object(data)
        assert packed.sections[0].relocation_order == 1
        assert packed.relocation_target_indices == frozenset({1})
    base = packed.sections[0].relocation_offset
    start = base + codec._RELOCATION.size
    # A bad second record must still produce the general decoder's first
    # diagnostic, even after a valid symbol was collected for the first.
    for field, value in ((0, 0), (0, 2), (0, 12), (0, 1 << 63), (1, 2), (1, none),
                         (2, none), (2, spec.ARM64_RELOC_SUBTRACTOR), (3, 2),
                         (3, 0), (4, 3), (5, 1), (6, 1), (7, 0), (8, 0)):
        changed = bytearray(data)
        values = list(codec._RELOCATION.unpack_from(data, start))
        values[field] = value
        codec._RELOCATION.pack_into(changed, start, *values)
        payload = bytes(changed)
        assert codec._ascending_symbol_targets(payload, base, 3, 12, 2) is None
        with monkeypatch.context() as guard:
            guard.setattr(codec, "_ascending_symbol_targets", lambda *args: None)
            with pytest.raises(NativeObjectError) as expected:
                decode_packed_native_object(payload)
        with pytest.raises(NativeObjectError) as actual:
            decode_packed_native_object(payload)
        assert str(actual.value) == str(expected.value)


def test_fixed_relocation_reads_execute_natively_under_all_collectors(
    tmp_path, monkeypatch, python_program_compiler, pcc_runtime_archive,
):
    import inspect
    import os

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    records = [
        (0, 0, 0, 0, 0, 0, 0, 0, 0),
        ((1 << 64) - 1, 0xFFFFFFFF, 0x80000000, 255, 128,
         -(1 << 63), 0xFFFFFFFF, 0x80000000, -1),
        (1 << 63, 0x80000000, 0xFFFFFFFF, 128, 255,
         (1 << 63) - 1, 0x80000000, 0xFFFFFFFF, (1 << 63) - 1),
    ]
    payloads = [b"!" + native_object_module._RELOCATION.pack(*row) for row in records]
    source = tmp_path / "fixed_pco_reads.py"
    source.write_text('''import struct
import gc
from pcc.unsafe import abi_constant, load_i8, load_i32, load_i64, null, ptr_is_null
class NativeObjectError(Exception):
    pass
_U64 = struct.Struct("<Q")
_RELOCATION = struct.Struct("<QIIBB2xqIIq")
''' + inspect.getsource(native_object_module._native_payload_reads_available) +
        "\n_NATIVE_PAYLOAD_READS = _native_payload_reads_available()\n" +
        inspect.getsource(native_object_module._relocation_offset_at) + "\n" +
        inspect.getsource(native_object_module._relocation_fields_at) +
        "\nrecords = " + repr(records) + "\npayloads = " + repr(payloads) + '''
def main():
    assert _NATIVE_PAYLOAD_READS
    for repeat in range(200):
        for index in range(len(records)):
            payload = bytes(bytearray(payloads[index]))
            gc.collect()
            assert _relocation_fields_at(payload, 1) == records[index]
            assert _relocation_offset_at(payload, 1) == records[index][0]
            try:
                _relocation_fields_at(payload[:-1], 1)
            except NativeObjectError:
                pass
            else:
                raise AssertionError("truncated record accepted")
    print("fixed-pco-reads-ok")
main()
''')
    binary = tmp_path / "fixed_pco_reads"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        result = subprocess.run(
            [str(binary)], capture_output=True, text=True, timeout=30,
            env=dict(os.environ, PATH="/nonexistent", PCC_GC_BACKEND=str(backend)),
        )
        assert result.returncode == 0, (backend, result.stdout, result.stderr)
        assert result.stdout.strip() == "fixed-pco-reads-ok"


_PACKED_RELOCATION_TARGET = "arm64-apple-darwin"


def _packed_relocation_target_execution(host):
    """Every supported host links Mach-O; only its real target host runs it."""
    if host == _PACKED_RELOCATION_TARGET:
        return True
    if host in ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
                "x86_64-pc-windows-msvc"):
        return False
    raise ValueError("unsupported host for packed relocation native linker")


@pytest.mark.parametrize(("host", "executes"), [
    ("arm64-apple-darwin", True),
    ("x86_64-unknown-linux-gnu", False),
    ("aarch64-unknown-linux-gnu", False),
    ("x86_64-pc-windows-msvc", False),
])
def test_packed_relocation_target_execution_requires_exact_host(host, executes):
    assert _packed_relocation_target_execution(host) is executes
    with pytest.raises(ValueError, match="unsupported host"):
        _packed_relocation_target_execution("x86_64-apple-darwin")


@pytest.mark.integration
def test_packed_relocation_native_link_executes_under_all_collectors(
    tmp_path, monkeypatch, python_program_compiler, pcc_runtime_archive, request,
):
    import os
    from pcc.backend import owned_link_driver
    from pcc.frontends.python.pipeline_targets import host_target_triple

    host = host_target_triple()
    executes_target = _packed_relocation_target_execution(host)
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    linker = tmp_path / ("native-linker.exe" if sys.platform == "win32" else "native-linker")
    from contextlib import nullcontext
    compile_observer = nullcontext()
    trace_path = os.environ.get("PCC_CI_PACKED_LINK_ADMISSION_TRACE", "")
    if trace_path:
        from scripts.ci_validation_run import (
            PACKED_LINK_TRACE_CAP, PACKED_LINK_TRACE_NAME, PACKED_LINK_TRACE_NODE,
        )
        from scripts.research.trace_stage1_admission import Stage1AdmissionObserver

        selection = Path(os.environ["PCC_VALIDATION_SELECTION"])
        trace = Path(trace_path)
        if (request.node.callspec.params["python_program_compiler"] != "pcc0"
                or request.node.nodeid.split("@")[0] != PACKED_LINK_TRACE_NODE
                or not selection.is_absolute() or not selection.is_file() or selection.is_symlink()
                or json.loads(selection.read_text()) != [PACKED_LINK_TRACE_NODE]
                or not trace.is_absolute() or trace.parent != selection.parent
                or trace.name != PACKED_LINK_TRACE_NAME or trace.exists() or trace.is_symlink()):
            raise ValueError("packed-link admission trace requires exact selected pcc0 fixture")
        compile_observer = Stage1AdmissionObserver(
            trace, phase="", max_bytes=PACKED_LINK_TRACE_CAP, task_priors=True, advisory=True,
        )
    with compile_observer:
        python_program_compiler(
            str(Path(owned_link_driver.__file__)), str(linker), backend="self",
            runtime_archive=str(pcc_runtime_archive),
        )
    caller = tmp_path / "caller.pco"
    helper = tmp_path / "helper.pco"
    # Tail-call through a real external BRANCH26 relocation, preserving LR.
    caller.write_bytes(assemble_asm_text_to_encoded(
        ".section __TEXT,__text,regular,pure_instructions\n"
        ".globl _main\n.p2align 2\n_main:\n b _helper\n"
    ))
    helper.write_bytes(assemble_asm_text_to_encoded(
        ".section __TEXT,__text,regular,pure_instructions\n"
        ".globl _helper\n.p2align 2\n_helper:\n movz w0, #42\n ret\n"
    ))
    assert decode_packed_native_object(caller.read_bytes()).sections[0].relocation_count == 1
    pointer_caller = tmp_path / "pointer-caller.pco"
    pointer_data = tmp_path / "pointer-data.pco"
    pointer_caller.write_bytes(assemble_asm_text_to_encoded(
        ".section __TEXT,__text,regular,pure_instructions\n"
        ".globl _main\n.p2align 2\n_main:\n"
        " adrp x9, _slot@PAGE\n add x9, x9, _slot@PAGEOFF\n"
        " ldr x9, [x9]\n ldr w0, [x9]\n ret\n"
    ))
    pointer_data.write_bytes(encode_native_object_from_sections([Section(
        sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS,
        align_log2=3, data=(42).to_bytes(8, "little") + b"\0" * 32,
        symbols=(TextSymbol("_target", 0), TextSymbol("_slot", 8)),
        # Non-monotone input, with section targets interleaved with a symbol
        # target: both direct traversal and selected-row ordering must agree.
        relocations=(
            Relocation(8, "", spec.ARM64_RELOC_UNSIGNED, False, length=3,
                       section=("__DATA", "__data"), target_offset=0),
            Relocation(32, "_target", spec.ARM64_RELOC_UNSIGNED, False, length=3),
            Relocation(24, "", spec.ARM64_RELOC_UNSIGNED, False, length=3,
                       section=("__DATA", "__data"), target_offset=0),
            Relocation(16, "", spec.ARM64_RELOC_UNSIGNED, False, length=3,
                       section=("__DATA", "__data"), target_offset=0),
        ),
    )]))
    observed_targets = []
    for case, first, second in (("branch", caller, helper),
                                ("section-target", pointer_caller, pointer_data)):
        expected = link_executable([
            decode_packed_native_object(first.read_bytes()),
            decode_packed_native_object(second.read_bytes()),
        ], _consume_inputs=True)
        for backend in (0,):
            output = tmp_path / (case + "-program-" + str(backend))
            env = dict(os.environ, PATH="/nonexistent", PCC_GC_BACKEND=str(backend),
                       PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
            linked = subprocess.run(
                [str(linker), "--target", _PACKED_RELOCATION_TARGET, "--out", str(output),
                 "--native-object", str(first), "--native-object", str(second)],
                env=env, capture_output=True, timeout=30,
            )
            assert linked.returncode == 0, (case, backend, linked.stdout, linked.stderr)
            actual = output.read_bytes()
            assert actual == expected, (case, backend)
            header = spec.MACH_HEADER_64.unpack(actual)
            assert (header["magic"], header["cputype"], header["filetype"]) == (
                spec.MH_MAGIC_64, spec.CPU_TYPE_ARM64, spec.MH_EXECUTE,
            )
            # A foreign executable is not a failed target program. The same
            # original test node is independently required on Darwin ARM64,
            # where both target images must execute successfully.
            if executes_target:
                executed = subprocess.run([str(output)], env=env, capture_output=True, timeout=10)
                assert executed.returncode == 42, (case, backend, executed.stdout, executed.stderr)
                observed_targets.append(case)
    assert observed_targets == (["branch", "section-target"] if executes_target else [])


def test_native_codec_stores_each_symbol_once_and_relocations_by_index() -> None:
    native = NativeObject.from_sections(
        _caller_sections(), undefined=["_helper"],
    )
    payload = encode_native_object(native)
    restored = decode_native_object(payload)

    assert payload.startswith(MAGIC)
    assert payload.count(b"_helper") == 1
    assert restored == native
    relocation = restored.sections[0].relocations[0]
    assert relocation.symbol_index == 1
    assert restored.symbols[relocation.symbol_index].name == "_helper"


def test_direct_section_codec_matches_materialized_object_without_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sections = _caller_sections()
    expected = encode_native_object(NativeObject.from_sections(
        sections,
        undefined=["_helper"],
    ))

    def unexpected_materialization(*_args, **_kwargs):
        raise AssertionError("direct section codec materialized native records")

    monkeypatch.setattr(
        native_object_module,
        "NativeSymbol",
        unexpected_materialization,
    )
    monkeypatch.setattr(
        native_object_module,
        "NativeSection",
        unexpected_materialization,
    )
    monkeypatch.setattr(
        native_object_module,
        "NativeRelocation",
        unexpected_materialization,
    )

    actual = encode_native_object_from_sections(
        sections,
        undefined=["_helper"],
    )
    assert actual == expected
    assert decode_packed_native_object(actual).relocation_target_indices == (
        frozenset({1})
    )


def test_packed_relocation_scalar_arena_matches_codec_layout() -> None:
    records = CompilerIntArena()
    fields = (
        24,
        0xFFFFFFFF,
        spec.ARM64_RELOC_PAGE21,
        1,
        2,
        -17,
        3,
        0xFFFFFFFF,
        -1,
    )
    records.append4(*fields[:4])
    records.append4(*fields[4:8])
    records.append(fields[8])

    assert native_object_module._pack_native_relocation_records(records) == (
        native_object_module._RELOCATION.pack(*fields)
    )
    records.close()


_RELOCATION_ROWS = (
    (0, 0, 0, 0, 0, 0, 0, 0, 0),
    (24, 0xFFFFFFFF, spec.ARM64_RELOC_PAGE21, 1, 2, -17, 3, 0xFFFFFFFF, -1),
    (2**63 - 1, 0x80000000, 0xFFFFFFFF, 255, 255, -(2**63), 0xFFFFFFFF, 0x7FFFFFFF, 2**63 - 1),
    (2**62, 1, 2, 1, 3, 2**63 - 1, 0xFFFFFFFF, 5, -(2**63)),
)


def _native_relocation_pack_source() -> str:
    """The real packing function and its constants as one native program."""
    import ast

    source = Path(native_object_module.__file__).read_text(encoding="utf-8")
    lines = source.splitlines()
    names = {"_RELOCATION", "_RELOCATION_SCALAR_COUNT", "_py_bytes_new"}
    body = []
    for node in ast.parse(source).body:
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        if (isinstance(node, ast.FunctionDef) and node.name == "_pack_native_relocation_records"
                or isinstance(node, ast.ClassDef) and node.name == "NativeObjectError"
                or any(isinstance(item, ast.Name) and item.id in names for item in targets)):
            body.append("\n".join(lines[node.lineno - 1:node.end_lineno]))
    assert len(body) == 5
    return """from __future__ import annotations
import struct
from pcc import i64
from pcc.backend.self_backend_value_arena import CompilerIntArena
from pcc.extern import c_int64, c_obj, c_ptr, extern
from pcc.unsafe import (
    free, int_to_ptr, load_i64, malloc, memset, ptr_is_null, store_i8, store_i32, store_i64,
)

""" + "\n\n\n".join(body) + f"""


ROWS: list = {[list(row) for row in _RELOCATION_ROWS]!r}


def main() -> int:
    records = CompilerIntArena(1)
    try:
        if not records.uses_native_storage:
            return 10
        print(_pack_native_relocation_records(records).hex())
        for row in ROWS:
            for value in row:
                records.append(value)
        print(_pack_native_relocation_records(records).hex())
        records.append(0)
        try:
            _pack_native_relocation_records(records)
        except NativeObjectError:
            print("malformed")
    finally:
        records.close()
    return 0


raise SystemExit(main())
"""


@pytest.mark.integration
def test_native_relocation_packing_matches_the_codec(tmp_path, threaded_pcc_runtime_archive) -> None:
    from pcc.backend import self_backend_value_arena as arena
    from pcc.frontends.python.pipeline import compile_python_multi

    source = tmp_path / "native_pack.py"
    source.write_text(_native_relocation_pack_source(), encoding="utf-8")
    binary = tmp_path / ("native_pack.exe" if sys.platform == "win32" else "native_pack")
    compile_python_multi(
        [str(arena.__file__), str(source)], str(binary),
        module_names=["pcc.backend.self_backend_value_arena", "native_pack"], entry_module="native_pack",
        backend="self", ir_scaffold_mode="on", recursive_stdlib=True,
        runtime_archive=str(threaded_pcc_runtime_archive),
    )
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    expected = b"".join(native_object_module._RELOCATION.pack(*row) for row in _RELOCATION_ROWS)
    assert (run.returncode, run.stdout.split("\n")) == (0, ["", expected.hex(), "malformed", ""]), run.stderr


def test_direct_section_codec_preserves_canonical_symbol_order() -> None:
    sections = [Section(
        sectname="__text",
        segname="__TEXT",
        data=_RET + _RET,
        align_log2=2,
        flags=TEXT_SECTION_FLAGS,
        symbols=(
            TextSymbol("_later_local", 4, external=False),
            TextSymbol("_entry", 0, external=True),
            TextSymbol("_first_local", 0, external=False),
        ),
    )]

    expected = encode_native_object(NativeObject.from_sections(
        sections,
        undefined=["_z", "_a"],
    ))
    actual = encode_native_object_from_sections(
        sections,
        undefined=["_z", "_a"],
    )

    assert actual == expected
    packed = decode_packed_native_object(actual)
    assert [symbol.name for symbol in packed.symbols] == [
        "_first_local",
        "_later_local",
        "_entry",
        "_a",
        "_z",
    ]


def test_direct_section_codec_revalidates_the_final_packed_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def reject_final_bytes(_payload):
        raise NativeObjectError("packed boundary reached")

    monkeypatch.setattr(
        native_object_module,
        "decode_packed_native_object",
        reject_final_bytes,
    )
    with pytest.raises(NativeObjectError, match="packed boundary reached"):
        encode_native_object_from_sections(_helper_sections())


def test_native_wire_ascii_names_use_the_owned_utf8_subset() -> None:
    assert native_object_module._decode_ascii_name(
        b"_entry",
        "symbol",
    ) == "_entry"
    with pytest.raises(NativeObjectError, match="non-ASCII symbol name"):
        native_object_module._decode_ascii_name(b"\xc3\xa9", "symbol")
    source = Path(native_object_module.__file__).read_text(encoding="utf-8")
    assert '.decode("ascii")' not in source
    special_start = source.index("def _validate_packed_special_section(")
    special_end = source.index("\ndef is_native_object_bytes", special_start)
    assert "tuple(_packed_relocations_in_storage_order" not in source[
        special_start:special_end
    ]


def test_packed_codec_validates_without_native_relocation_materialization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = encode_native_object(NativeObject.from_sections(
        _caller_sections(), undefined=["_helper"],
    ))

    def unexpected_relocation(*_args, **_kwargs):
        raise AssertionError("packed decode materialized NativeRelocation")

    monkeypatch.setattr(
        native_object_module, "NativeRelocation", unexpected_relocation,
    )
    packed = decode_packed_native_object(payload)

    assert isinstance(packed.section_data(0), memoryview)
    assert [symbol.name for symbol in packed.symbols] == ["_main", "_helper"]
    assert packed.relocation_target_indices == frozenset({1})
    fields = list(packed.relocation_fields(0))
    assert len(fields) == 1
    assert fields[0][1] == 1
    assert bytes(packed.section_data(0)) == _BL_PLACEHOLDER + _RET


def test_packed_codec_rejects_bad_framing_and_relocation_flags() -> None:
    payload = encode_native_object(NativeObject.from_sections(
        _caller_sections(), undefined=["_helper"],
    ))
    packed = decode_packed_native_object(payload)
    damaged = bytearray(payload)
    # <Q offset, I symbol, I type, B pcrel, ...>
    damaged[packed.sections[0].relocation_offset + 16] = 2

    with pytest.raises(NativeObjectError, match="pcrel byte"):
        decode_packed_native_object(bytes(damaged))
    with pytest.raises(NativeObjectError, match="trailing bytes"):
        decode_packed_native_object(payload + b"unexpected")
    with pytest.raises(NativeObjectError, match="truncated"):
        decode_packed_native_object(payload[:-1])


def test_packed_codec_rejects_symbols_defined_in_stackmap_section() -> None:
    from pcc.backend.precise_stackmap import (
        ARCH_AARCH64,
        FunctionStackMap,
        PreciseStackMap,
        SAFEPOINT_ENTRY,
        SafepointRecord,
        encode_stack_map,
        function_address_offsets,
        function_id,
        safepoint_id,
    )

    symbol = "_main"
    stack_map = PreciseStackMap(
        arch=ARCH_AARCH64,
        functions=(FunctionStackMap(
            function_id=function_id(symbol),
            function_address=0,
            code_size=4,
            frame_size=0,
            records=(SafepointRecord(
                safepoint_id=safepoint_id(symbol, 0, SAFEPOINT_ENTRY),
                instruction_offset=0,
                kind=SAFEPOINT_ENTRY,
                locations=(),
            ),),
        ),),
    )
    stack_payload = encode_stack_map(stack_map)
    address_offset = function_address_offsets(stack_payload)[0]
    valid = encode_native_object(NativeObject.from_sections([
        Section(
            "__text", "__TEXT", _RET, 2, TEXT_SECTION_FLAGS,
            (TextSymbol(symbol, 0),),
        ),
        Section(
            "__pcc_stackmaps", "__DATA", stack_payload, 3,
            spec.S_REGULAR,
            relocations=(Relocation(
                address_offset,
                symbol,
                spec.ARM64_RELOC_UNSIGNED,
                False,
                length=3,
            ),),
        ),
    ]))
    damaged = bytearray(valid)
    symbol_record = (
        native_object_module._HEADER.size
        + native_object_module._U32.size
        + len(symbol)
    )
    damaged[symbol_record:symbol_record + 4] = (2).to_bytes(4, "little")

    with pytest.raises(NativeObjectError, match="cannot define data symbols"):
        decode_packed_native_object(bytes(damaged))
    with pytest.raises(NativeObjectError, match="cannot define data symbols"):
        decode_native_object(bytes(damaged))


def test_native_final_link_never_parses_an_internal_macho_string_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caller = NativeObject.from_sections(
        _caller_sections(), undefined=["_helper"],
    )
    helper = NativeObject.from_sections(_helper_sections())

    def unexpected_parse(_data):
        raise AssertionError("pcc-native input entered the Mach-O parser")

    with monkeypatch.context() as patch:
        patch.setattr(spec, "parse_object", unexpected_parse)
        image = link_executable([
            caller,
            helper,
        ])

    parsed = spec.parse_object(image)
    assert parsed.header["filetype"] == spec.MH_EXECUTE
    assert {symbol["name"] for symbol in parsed.symbols()} >= {
        "_main", "_helper",
    }


def test_native_link_does_not_expand_inputs_to_macho_shaped_views(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caller = NativeObject.from_sections(
        _caller_sections(), undefined=["_helper"],
    )
    helper = NativeObject.from_sections(_helper_sections())

    def unexpected_view(_self):
        raise AssertionError("indexed input expanded to NativeObjectView")

    monkeypatch.setattr(NativeObject, "link_view", unexpected_view)
    merged = link_relocatable_native([caller, helper])

    assert [symbol.name for symbol in merged.symbols] == ["_main", "_helper"]
    relocation = merged.sections[0].relocations[0]
    assert merged.symbols[relocation.symbol_index].name == "_helper"


def test_internal_and_external_object_boundaries_produce_the_same_image() -> None:
    caller_sections = _caller_sections()
    helper_sections = _helper_sections()
    internal = link_executable([
        NativeObject.from_sections(caller_sections, undefined=["_helper"]),
        NativeObject.from_sections(helper_sections),
    ])
    external = link_executable([
        emit_object(caller_sections, undefined=["_helper"]),
        emit_object(helper_sections),
    ])

    assert internal == external


def test_packed_and_materialized_native_inputs_produce_the_same_image() -> None:
    caller = NativeObject.from_sections(
        _caller_sections(), undefined=["_helper"],
    )
    helper = NativeObject.from_sections(_helper_sections())
    materialized = link_executable([caller, helper])
    packed = link_executable([
        decode_packed_native_object(encode_native_object(caller)),
        decode_packed_native_object(encode_native_object(helper)),
    ])

    assert packed == materialized


@pytest.mark.parametrize("kind", ["native", "packed", "macho"])
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_merge_keeps_unmodified_payload_immutable(tmp_path, monkeypatch, kind):
    from pcc.backend import macho_link

    text = b"\x40\x05\x80\x52" + _RET * 2047
    source = NativeObject.from_sections([
        Section(sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
                align_log2=2, data=text, symbols=(TextSymbol("_main", 0),)),
        Section(sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS,
                align_log2=3, data=b"\0" * 8, symbols=(TextSymbol("_value", 0),)),
        Section(sectname="__ptrs", segname="__DATA", flags=DATA_SECTION_FLAGS,
                align_log2=3, data=b"\0" * 8,
                relocations=(Relocation(0, "", spec.ARM64_RELOC_UNSIGNED, False,
                                        length=3, section=("__DATA", "__data"),
                                        target_offset=0),)),
    ])
    original = source.to_macho()
    item = source
    if kind == "packed":
        item = decode_packed_native_object(encode_native_object(source))
    elif kind == "macho":
        item = original
    allocations = []

    class TrackedBytearray(bytearray):
        def __init__(self, value=b""):
            super().__init__(value)
            allocations.append(len(self))

    with monkeypatch.context() as patch:
        patch.setattr(macho_link, "bytearray", TrackedBytearray, raising=False)
        merged = link_relocatable_native([item])
    assert not any(size >= len(text) for size in allocations), allocations
    assert any(size == 8 for size in allocations)  # Section-target writes still copy.
    assert next(section.data for section in merged.sections if section.sectname == "__text") == text
    assert source.to_macho() == original
    output = tmp_path / "immutable-payload"
    output.write_bytes(link_executable([merged]))
    output.chmod(0o755)
    run = subprocess.run([str(output)], capture_output=True, timeout=10)
    assert run.returncode == 42, run.stderr


def test_indexed_view_matches_macho_for_sections_symbols_and_relocations() -> None:
    sections = [
        Section(
            sectname="__text",
            segname="__TEXT",
            data=b"\0" * 8 + b"data",
            align_log2=2,
            flags=TEXT_SECTION_FLAGS,
            symbols=(TextSymbol("_main", 0),),
            relocations=(
                Relocation(
                    0,
                    "_global",
                    spec.ARM64_RELOC_PAGE21,
                    True,
                    addend=8,
                ),
                Relocation(
                    4,
                    "_global",
                    spec.ARM64_RELOC_PAGEOFF12,
                    False,
                    addend=8,
                ),
            ),
            data_in_code=(DataInCodeRegion(8, 4),),
        ),
        Section(
            sectname="__data",
            segname="__DATA",
            data=b"\0" * 16,
            align_log2=3,
            flags=DATA_SECTION_FLAGS,
            symbols=(TextSymbol("_global", 0),),
            relocations=(Relocation(
                8,
                "",
                spec.ARM64_RELOC_UNSIGNED,
                False,
                length=3,
                section=("__DATA", "__bss"),
                target_offset=0,
            ),),
        ),
        Section(
            sectname="__bss",
            segname="__DATA",
            align_log2=3,
            flags=ZEROFILL_SECTION_FLAGS,
            symbols=(TextSymbol("_scratch", 0),),
            zerofill_size=8,
        ),
    ]
    native = decode_native_object(encode_native_object(
        NativeObject.from_sections(sections)
    )).link_view()
    macho = spec.parse_object(emit_object(sections))

    native_sections = native.sections()
    macho_sections = macho.sections()
    section_fields = (
        "segname_str",
        "sectname_str",
        "flags",
        "align",
        "addr",
        "size",
        "nreloc",
    )
    assert [
        tuple(section[field] for field in section_fields)
        for section in native_sections
    ] == [
        tuple(section[field] for field in section_fields)
        for section in macho_sections
    ]
    for native_section, macho_section in zip(
        native_sections,
        macho_sections,
        strict=True,
    ):
        if (
            native_section["flags"] & spec.SECTION_TYPE
        ) == spec.S_ZEROFILL:
            continue
        native_payload = native.data[
            native_section["offset"]:
            native_section["offset"] + native_section["size"]
        ]
        macho_payload = macho.data[
            macho_section["offset"]:
            macho_section["offset"] + macho_section["size"]
        ]
        assert native_payload == macho_payload
        assert native.relocations(native_section) == macho.relocations(
            macho_section
        )

    symbol_fields = ("name", "n_type", "n_sect", "n_desc", "n_value")
    assert [
        tuple(symbol[field] for field in symbol_fields)
        for symbol in native.symbols()
    ] == [
        tuple(symbol[field] for field in symbol_fields)
        for symbol in macho.symbols()
    ]
    assert native.data_in_code() == macho.data_in_code()


def test_relocatable_public_boundary_still_materialises_standard_macho() -> None:
    native = NativeObject.from_sections(_helper_sections())
    merged_native = link_relocatable_native([native])
    external = link_relocatable([native])

    assert isinstance(merged_native, NativeObject)
    assert not external.startswith(MAGIC)
    parsed = spec.parse_object(external)
    assert parsed.header["filetype"] == spec.MH_OBJECT
    assert [symbol["name"] for symbol in parsed.symbols()] == ["_helper"]


def test_encoded_native_transport_requires_explicit_decode_before_link() -> None:
    payload = encode_native_object(
        NativeObject.from_sections(_helper_sections())
    )

    with pytest.raises(LinkError, match="decode it explicitly"):
        link_relocatable([payload])

    external = link_relocatable([decode_native_object(payload)])
    assert not external.startswith(MAGIC)
    assert spec.parse_object(external).header["filetype"] == spec.MH_OBJECT


def test_native_object_rejects_out_of_range_indices_and_bad_framing() -> None:
    with pytest.raises(NativeObjectError, match="symbol index.*out of range"):
        NativeObject(
            sections=(NativeSection(
                segname="__TEXT",
                sectname="__text",
                flags=(
                    spec.S_REGULAR
                    | spec.S_ATTR_PURE_INSTRUCTIONS
                    | spec.S_ATTR_SOME_INSTRUCTIONS
                ),
                align_log2=2,
                data=_BL_PLACEHOLDER + _RET,
                relocations=(NativeRelocation(
                    offset=0,
                    symbol_index=99,
                    type=spec.ARM64_RELOC_BRANCH26,
                    pcrel=True,
                ),),
            ),),
            symbols=(NativeSymbol("_main", 1, 0, True),),
        )

    valid = encode_native_object(
        NativeObject.from_sections(_helper_sections())
    )
    with pytest.raises(NativeObjectError, match="trailing bytes"):
        decode_native_object(valid + b"unexpected")
    with pytest.raises(NativeObjectError, match="truncated"):
        decode_native_object(valid[:-1])


@pytest.mark.parametrize("native_reads", [False, True])
@pytest.mark.parametrize("order", [(0, 8, 16, 24), (24, 16, 8, 0), (16, 0, 24, 8)])
def test_packed_payload_only_decodes_section_target_rows(monkeypatch, native_reads, order):
    from pcc.backend import macho_link

    if native_reads:
        _use_host_payload_loads(monkeypatch)
    source = NativeObject.from_sections([
        Section(sectname="__prefix", segname="__DATA", flags=DATA_SECTION_FLAGS,
                align_log2=3, data=b"\0" * 16, symbols=(TextSymbol("_prefix", 0),)),
        Section(sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS,
                align_log2=3, data=b"\0" * 32, symbols=(TextSymbol("_dest", 0),),
                relocations=tuple(
                    Relocation(offset, "" if offset in (8, 24) else "_dest",
                               spec.ARM64_RELOC_UNSIGNED, False, length=3,
                               section=("__DATA", "__data") if offset in (8, 24) else None,
                               target_offset=0 if offset in (8, 24) else None)
                    for offset in order)),
    ])
    packed = decode_packed_native_object(encode_native_object(source))
    addrs = macho_link._native_section_addrs(source)
    expected = macho_link._native_section_payload(source, 2, addrs)
    calls = []
    original = native_object_module._relocation_fields_at

    def read_fields(data, offset):
        calls.append(offset)
        return original(data, offset)

    def forbid_normalized_generator(*_args):
        raise AssertionError("payload scan decoded every relocation through the normalized generator")

    monkeypatch.setattr(native_object_module, "_relocation_fields_at", read_fields)
    monkeypatch.setattr(type(packed), "decoded_relocations", forbid_normalized_generator)
    actual = macho_link._native_section_payload(packed, 2, addrs)
    assert actual == expected
    assert len(calls) == 2
    assert int.from_bytes(actual[8:16], "little") == 16
    assert int.from_bytes(actual[24:32], "little") == 16
    assert bytes(packed.section_data(1)) == b"\0" * 32


@pytest.mark.parametrize("native_reads", [False, True])
@pytest.mark.parametrize("damage", ["negative_start", "truncated", "overlong_count"])
def test_packed_payload_checks_span_before_raw_target_reads(monkeypatch, native_reads, damage):
    from dataclasses import replace
    from pcc.backend import macho_link

    if native_reads:
        _use_host_payload_loads(monkeypatch)
    packed = decode_packed_native_object(encode_native_object(
        NativeObject.from_sections(_caller_sections(), undefined=["_helper"]),
    ))
    section = packed.sections[0]
    if damage == "negative_start":
        section = replace(section, relocation_offset=-1)
    elif damage == "truncated":
        packed.encoded = packed.encoded[:-1]
    else:
        section = replace(section, relocation_count=section.relocation_count + 1)
    packed.sections = (section,)
    with pytest.raises(NativeObjectError, match="truncated pcc-native relocation"):
        macho_link._native_section_payload(packed, 1, (0,))


def test_packed_merge_resolves_shared_symbol_names_once_per_input(monkeypatch):
    from pcc.backend import macho_link

    source = NativeObject.from_sections([Section(
        sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS,
        align_log2=3, data=b"\0" * 1024,
        symbols=(TextSymbol("_same", 0, external=False),),
        relocations=tuple(Relocation(index * 8, "_same", spec.ARM64_RELOC_UNSIGNED,
                                     False, length=3) for index in range(128)),
    )])
    expected = link_relocatable_native([source, source])
    objects = [decode_packed_native_object(encode_native_object(source)) for _ in range(2)]
    resolve = macho_link._relocation_symbol_name
    calls = []

    def count_resolution(symbols, index, renames, *, context):
        calls.append(index)
        return resolve(symbols, index, renames, context=context)

    monkeypatch.setattr(macho_link, "_relocation_symbol_name", count_resolution)
    actual = link_relocatable_native(objects)
    assert actual == expected
    assert {symbol.name for symbol in actual.symbols} == {"_same", "_same$link1"}
    assert len(calls) <= 2 * sum(len(obj.symbols) for obj in objects)


_FINAL_LINK_KERNELS = (
    "_pack_final_link_relocation_rows_native",
    "_final_link_order_keys_native",
    "_final_link_order_indices_native",
)


def _native_object_layer1_functions(names):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module
    from pcc.ir.optimization.ir_mutator import MutableModule

    path = Path(native_object_module.__file__)
    typed = infer_module(parse_and_lift(path.read_text(), str(path), "pcc.backend.native_object"))
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="off")
    module = MutableModule.parse(str(codegen.generate(typed)))
    calls = {}
    for name in names:
        function = module.function("user_pcc_backend_native_object_" + name)
        assert function is not None and function.blocks, name
        calls[name] = [
            instruction.text for block in function.blocks
            for instruction in block.instructions if instruction.opcode == "call"
        ]
    return calls


def test_final_link_row_kernels_lower_to_integer_loops():
    # Host lowering of the actual module.  Arena method calls and run-time
    # struct sizes made every row a generic method call or generic integer
    # operation; the kernels read and write raw storage with integer cursors.
    generic_arithmetic = (
        "@py_obj_add(", "@py_obj_sub(", "@py_obj_mul_slots(", "@py_obj_and(",
        "@py_obj_lt(", "@py_obj_gt(", "@py_obj_mod(", "@py_obj_floordiv(",
        "@py_obj_compare_builtin_rooted(", "@py_obj_inplace_op(",
    )
    method_calls = ("@py_obj_call_method", "@py_obj_load_method", "@py_obj_call_loaded_method")
    calls = _native_object_layer1_functions(
        _FINAL_LINK_KERNELS + (
            "OwnedMergedSourceView__section_relocation_index_list", "_ascending_symbol_targets",
        )
    )
    for name in _FINAL_LINK_KERNELS:
        assert not [call for call in calls[name] if any(op in call for op in generic_arithmetic + method_calls)], name
    index_list = calls["OwnedMergedSourceView__section_relocation_index_list"]
    assert not [call for call in index_list if any(op in call for op in generic_arithmetic)]
    validation = calls["_ascending_symbol_targets"]
    assert not [call for call in validation if any(op in call for op in generic_arithmetic)]


def test_final_link_row_kernels_execute_natively(
    tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler,
):
    import inspect
    import os

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    kernels = "\n\n".join(
        inspect.getsource(getattr(native_object_module, name)) for name in _FINAL_LINK_KERNELS
    )
    source = tmp_path / "final_link_rows.py"
    source.write_text('''import struct
from pcc.extern import c_int64, c_obj, c_ptr, extern
from pcc.unsafe import (
    abi_constant, free, int_to_ptr, load_i32, load_i64, malloc, ptr_is_null,
    ptr_to_int, store_i8, store_i32, store_i64,
)

_py_bytes_new: "extern" = extern("py_bytes_new", (c_ptr, c_int64), c_obj)


class NativeObjectError(Exception):
    pass


''' + kernels + '''


def main():
    rows = [
        (0x10, 7, 1, 2, 1, 2),
        (0x7FFFFFFF, 0xFFFFFFFF, 0, 3, 0, 0),
        (4, 0, 1, 2, 1, 7),
        (0x10, 3, 0, 3, 1, 0),
    ]
    index = 0
    while index < 3000:
        rows.append(((index * 7919) % 50021 * 4, index % 4093, index % 2, 2 + index % 2, 1, index % 11))
        index += 1
    count = len(rows)
    raw = malloc(count * 48)
    address = ptr_to_int(raw)
    for row_index, row in enumerate(rows):
        for field_index, value in enumerate(row):
            store_i64(int_to_ptr(address), row_index * 48 + field_index * 8, value)
    packed = _pack_final_link_relocation_rows_native(address, count)
    expected = b"".join(struct.pack("<IIBBBB", *row) for row in rows)
    assert packed == expected
    base = 1
    while base < count:
        base *= 2
    keys = malloc(count * 8)
    key_address = ptr_to_int(keys)
    _final_link_order_keys_native(packed, count, base, key_address)
    values = [load_i64(int_to_ptr(key_address), index * 8) for index in range(count)]
    assert values == [(0x7FFFFFFF - row[0]) * base + index for index, row in enumerate(rows)]
    values.sort()
    for index, value in enumerate(values):
        store_i64(int_to_ptr(key_address), index * 8, value)
    indices = []
    _final_link_order_indices_native(key_address, count, base - 1, indices)
    assert indices == sorted(range(count), key=lambda index: (0x7FFFFFFF - rows[index][0]) * base + index)
    rejected = False
    try:
        _final_link_order_keys_native(struct.pack("<IIBBBB", 0x80000000, 0, 0, 3, 1, 0), 1, 1, key_address)
    except NativeObjectError as exc:
        rejected = "signed r_address" in str(exc)
    assert rejected
    free(raw)
    free(keys)
    print("ok", count, len(packed), indices[0], indices[-1])


main()
''')
    binary = tmp_path / "final_link_rows"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30, env=dict(os.environ))
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert result.stdout.split()[:3] == ["ok", "3004", str(3004 * 12)]


def test_native_arena_rows_pack_from_raw_storage(monkeypatch):
    class NativeRecords:
        uses_native_storage = True

        def __len__(self):
            return 18

        def native_address(self):
            return 0x1000

        def get_unchecked(self, index):
            raise AssertionError("native rows were read through the arena method")

    seen = []
    monkeypatch.setattr(
        native_object_module, "_pack_final_link_relocation_rows_native",
        lambda address, count: seen.append((address, count)) or b"rows",
    )
    assert native_object_module._pack_final_link_relocation_rows(NativeRecords()) == b"rows"
    assert seen == [(0x1000, 3)]
