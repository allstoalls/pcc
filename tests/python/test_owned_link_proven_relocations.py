"""The owned final link validates each relocation once.

``decode_packed_native_object`` validates every relocation record against its
input section.  ``link_relocatable_native`` then shifts the records into the
merged sections, and ``OwnedMergedSourceView`` used to run the full
``_validate_relocation`` over all of them again -- 13.7% of a native Stage2
link.  Records copied from packed inputs now form a proven prefix per merged
section when the merge kept them in range and on the instruction grid; the
view only bounds-checks and claims their offsets.  Records the merge creates
(rebased section targets) and records from any other input source are still
validated in full.
"""
from __future__ import annotations

import pytest

from pcc.backend import macho_spec as spec
from pcc.backend import native_object as native_object_module
from pcc.backend.macho_exec import link_executable
from tests.darwin_system_library import lend_system_library
from pcc.backend.macho_link import link_relocatable_native
from pcc.backend.macho_obj import (
    DATA_SECTION_FLAGS,
    TEXT_SECTION_FLAGS,
    Relocation,
    Section,
    TextSymbol,
)
from pcc.backend.native_object import (
    NativeObject,
    NativeObjectError,
    OwnedMergedSourceView,
    decode_packed_native_object,
    encode_native_object,
)

_RET = bytes.fromhex("c0035fd6")
_BL_PLACEHOLDER = bytes.fromhex("00000094")


def _caller() -> NativeObject:
    return NativeObject.from_sections([Section(
        sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
        align_log2=2, data=_BL_PLACEHOLDER + _BL_PLACEHOLDER + _RET,
        symbols=(TextSymbol("_main", 0),),
        relocations=(
            Relocation(offset=0, symbol="_helper", type=spec.ARM64_RELOC_BRANCH26, pcrel=True),
            Relocation(offset=4, symbol="_helper", type=spec.ARM64_RELOC_BRANCH26, pcrel=True),
        ),
    )], undefined=["_helper"])


def _helper() -> NativeObject:
    return NativeObject.from_sections([Section(
        sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
        align_log2=2, data=_RET, symbols=(TextSymbol("_helper", 0),),
    )])


def _packed(obj: NativeObject):
    return decode_packed_native_object(encode_native_object(obj))


def _count_full_validations(monkeypatch) -> list:
    calls = []
    original = native_object_module._validate_relocation

    def counting(section, relocation, known, section_by_name):
        calls.append(relocation.offset)
        return original(section, relocation, known, section_by_name)

    monkeypatch.setattr(native_object_module, "_validate_relocation", counting)
    return calls


def test_packed_inputs_link_identically_without_revalidation(monkeypatch):
    expected = link_executable([_caller(), _helper()])
    inputs = [_packed(_caller()), _packed(_helper())]
    calls = _count_full_validations(monkeypatch)
    actual = link_executable(
        inputs, _consume_inputs=True, _direct_source_view=True,
    )
    assert actual == expected
    assert calls == []


def test_non_packed_input_closes_the_proven_prefix(monkeypatch):
    inputs = [_caller(), _packed(_helper())]
    calls = _count_full_validations(monkeypatch)
    view = link_relocatable_native(inputs, _source_view=True)
    assert sorted(calls) == [0, 4]
    assert view.sections()[0]["nreloc"] == 2


def test_rebased_section_targets_are_still_validated(monkeypatch):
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
    inputs = [_packed(source)]
    calls = _count_full_validations(monkeypatch)
    actual = link_executable(
        inputs, _consume_inputs=True, _direct_source_view=True,
    )
    assert actual == expected
    assert calls == [0]


def test_data_input_merged_into_a_code_section_is_revalidated(monkeypatch):
    """Decode held a data section's records to no instruction grid; once
    attributes make the merged section code, the view checks them in full."""
    data_flags = TEXT_SECTION_FLAGS & ~spec.S_ATTR_PURE_INSTRUCTIONS
    data_side = NativeObject.from_sections([Section(
        sectname="__text", segname="__TEXT", flags=data_flags,
        align_log2=3, data=b"\0" * 8, symbols=(TextSymbol("_table", 0),),
        relocations=(Relocation(
            0, "_main", spec.ARM64_RELOC_UNSIGNED, False, length=3,
        ),),
    )], undefined=["_main"])
    code_side = NativeObject.from_sections([Section(
        sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
        align_log2=2, data=_RET, symbols=(TextSymbol("_main", 0),),
    )])
    inputs = [_packed(data_side), _packed(code_side)]
    calls = _count_full_validations(monkeypatch)
    link_relocatable_native(inputs, _source_view=True)
    assert calls == [0]


def _one_section(relocations) -> tuple:
    return (Section(
        sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
        align_log2=2, data=_BL_PLACEHOLDER + _RET,
        symbols=(TextSymbol("_main", 0),),
        relocations=list(relocations),
    ),)


def test_proven_records_still_fail_closed_on_range_and_duplicates():
    branch = spec.ARM64_RELOC_BRANCH26
    outside = Relocation(offset=8, symbol="_x", type=branch, pcrel=True)
    with pytest.raises(NativeObjectError, match="outside"):
        OwnedMergedSourceView(
            _one_section([outside]), undefined=["_x"], proven_relocations=(1,),
        )
    twice = Relocation(offset=0, symbol="_x", type=branch, pcrel=True)
    with pytest.raises(NativeObjectError, match="multiple relocation"):
        OwnedMergedSourceView(
            _one_section([twice, twice]), undefined=["_x"],
            proven_relocations=(2,),
        )
    with pytest.raises(NativeObjectError, match="proven relocation prefix"):
        OwnedMergedSourceView(
            _one_section([twice]), undefined=["_x"], proven_relocations=(2,),
        )


def test_records_after_the_prefix_are_validated_in_full():
    branch = spec.ARM64_RELOC_BRANCH26
    good = Relocation(offset=0, symbol="_x", type=branch, pcrel=True)
    unknown = Relocation(offset=4, symbol="_nowhere", type=branch, pcrel=True)
    with pytest.raises(NativeObjectError, match="unknown symbol"):
        OwnedMergedSourceView(
            _one_section([good, unknown]), undefined=["_x"],
            proven_relocations=(1,),
        )


@pytest.mark.parametrize("count", [32, 128, 512])
def test_disjoint_ordered_text_uses_final_symbol_numbers_and_keeps_row_order(count, monkeypatch):
    from pcc.backend import macho_link

    def unit(name, callee):
        return _packed(NativeObject.from_sections([Section(
            sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
            align_log2=4, data=_BL_PLACEHOLDER * count + _RET,
            symbols=(TextSymbol(name, 0),),
            relocations=tuple(Relocation(i * 4, callee, spec.ARM64_RELOC_BRANCH26, True)
                              for i in range(count)),
        )], undefined=[callee]))

    inputs = [unit("_main", "_z"), unit("_z", "_main")]
    expected = link_relocatable_native(inputs, _source_view=True, _final_executable=True)

    def reject_materialization(*args, **kwargs):
        pytest.fail("ordered extern inputs must not expand to individual Relocations")

    monkeypatch.setattr(macho_link, "_read_placed_section_relocations", reject_materialization)
    actual = link_relocatable_native(
        inputs, _consume_inputs=True, _source_view=True, _final_executable=True,
    )
    assert inputs == []
    assert actual.sections() == expected.sections()
    assert actual.symbols() == expected.symbols()
    assert actual._payloads == expected._payloads
    assert actual._raw_relocations == expected._raw_relocations
    assert len(actual._raw_relocations[0]) == count * 2 * 12
    runs = actual._ordered_text_runs(actual.sections()[0], actual._raw_relocations[0])
    assert runs == ((0, count), (count, count))
    assert actual._text_run_indices(runs) == expected.compact_relocation_index_list(
        expected.sections()[0], ordered=True,
    )


def test_ordered_extern_proof_is_bound_to_the_decoded_input(monkeypatch):
    caller = _packed(_caller())
    assert caller.has_ordered_extern_rows(0)
    caller.encoded = bytes(bytearray(caller.encoded))
    assert not caller.has_ordered_extern_rows(0)
    rebuilt = native_object_module.PackedNativeObject(
        caller.encoded, caller.sections, caller.symbols,
    )
    assert not rebuilt.has_ordered_extern_rows(0)

    def reject_projection(*args):
        pytest.fail("an unproven input must retain the ordinary merge")

    monkeypatch.setattr(native_object_module, "_project_ordered_text_rows", reject_projection)
    for inputs in ([caller, _packed(_helper())], [_packed(_caller()), _helper()]):
        result = link_relocatable_native(
            inputs, _consume_inputs=True, _source_view=True, _final_executable=True,
        )
        assert result.sections()[0]["nreloc"] == 2


def test_final_link_skips_sort_only_for_original_disjoint_text_rows(monkeypatch):
    from pcc.backend.macho_exec import link_prepared_executable

    def inputs():
        return [_packed(_caller()), _packed(_helper())]

    expected = link_executable(inputs())
    view = link_relocatable_native(
        inputs(), _source_view=True, _consume_inputs=True, _final_executable=True,
    )
    rows = view._raw_relocations[0]
    sec = view.sections()[0]
    assert view._ordered_text_runs(sec, rows) == ((0, 2),)
    copy = bytes(bytearray(rows))
    assert view._ordered_text_runs(sec, copy) is None
    original = OwnedMergedSourceView._section_relocation_index_list

    def check(self, buffer, ordered):
        assert buffer is not rows
        return original(self, buffer, ordered)

    monkeypatch.setattr(OwnedMergedSourceView, "_section_relocation_index_list", check)
    assert link_prepared_executable(view) == expected
    assert view.compact_relocation_rows(sec) is rows


def test_consuming_executable_releases_private_row_tables(monkeypatch):
    from pcc.backend import macho_exec

    expected = link_executable([_caller(), _helper()])
    prepare = macho_exec.prepare_executable_object
    captured = []

    def observe(*args, **kwargs):
        view = prepare(*args, **kwargs)
        assert view._raw_relocations and view._text_runs and view._symbol_index
        captured.append(view)
        return view

    monkeypatch.setattr(macho_exec, "prepare_executable_object", observe)
    actual = link_executable(
        [_packed(_caller()), _packed(_helper())], _consume_inputs=True, _direct_source_view=True,
    )
    assert actual == expected
    view, = captured
    assert not view._raw_relocations and not view._text_runs and not view._symbol_index


def test_private_symbol_rows_match_the_named_macho_fields():
    section = Section(
        "__text", "__TEXT", _RET * 3, flags=TEXT_SECTION_FLAGS, align_log2=2,
        symbols=(
            TextSymbol("_external", 0, weak_definition=True),
            TextSymbol("_local", 4, external=False),
            TextSymbol("_private", 8, private_external=True),
        ),
    )
    args = ([section], ["_weak", "_strong"], {"_weak"}, [0x100000010])
    named = native_object_module._final_symbol_rows(*args)
    private = native_object_module._final_symbol_rows(*args, positional=True)
    assert [r[0] for r in private] == ["_local", "_external", "_private", "_strong", "_weak"]
    fields = ("name", "n_type", "n_sect", "n_desc", "n_value")
    assert [tuple(row[key] for key in fields) for row in named] == private
    assert private[1][3:] == (spec.N_WEAK_DEF, 0x100000010)
    assert private[2][1] & spec.N_PEXT
    assert private[-1][3] == spec.N_WEAK_REF


def test_final_link_reads_private_symbols_without_publishing_dictionaries():
    from pcc.backend import macho_exec

    view = link_relocatable_native([_caller(), _helper()], _source_view=True)
    rows = view._symbols
    assert rows and all(type(row) is tuple for row in rows)
    image = macho_exec.link_prepared_executable(view, export_symbols=("_helper",))
    assert image == link_executable([_caller(), _helper()], export_symbols=("_helper",))
    assert view._symbols is rows

    exposed = link_relocatable_native([_caller(), _helper()], _source_view=True)
    published = exposed.symbols()
    assert exposed.symbols() is published
    entry = next(row for row in published if row["name"] == "_main")
    entry["n_sect"] = 0
    with pytest.raises(macho_exec.LinkError, match="names section 0"):
        macho_exec.link_prepared_executable(exposed)
    assert exposed.symbols() is published


def _macho(obj: NativeObject) -> bytes:
    return obj.to_macho()


def _mixed_text_inputs():
    """Branches, page pairs, a scaled load, a local label and an import."""
    adrp = bytes.fromhex("00000090")
    add = bytes.fromhex("00000091")
    ldr = bytes.fromhex("000040f9")
    main = NativeObject.from_sections([
        Section(
            sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS, align_log2=2,
            data=_BL_PLACEHOLDER + adrp + add + adrp + ldr + _BL_PLACEHOLDER + _RET,
            symbols=(TextSymbol("_main", 0),),
            relocations=(
                Relocation(0, "_helper", spec.ARM64_RELOC_BRANCH26, True),
                Relocation(4, "_value", spec.ARM64_RELOC_PAGE21, True),
                Relocation(8, "_value", spec.ARM64_RELOC_PAGEOFF12, False),
                Relocation(12, "_other", spec.ARM64_RELOC_GOT_LOAD_PAGE21, True),
                Relocation(16, "_other", spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12, False),
                Relocation(20, "_malloc", spec.ARM64_RELOC_BRANCH26, True),
            ),
        ),
        Section(
            sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS, align_log2=3,
            data=b"\0" * 16, symbols=(TextSymbol("_pad", 0), TextSymbol("_value", 8)),
        ),
    ], undefined=["_helper", "_other", "_malloc"])
    helper = NativeObject.from_sections([
        Section(
            sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS, align_log2=4,
            data=adrp + ldr + _BL_PLACEHOLDER + _RET, symbols=(TextSymbol("_helper", 0),),
            relocations=(
                Relocation(0, "_other", spec.ARM64_RELOC_PAGE21, True),
                Relocation(4, "_other", spec.ARM64_RELOC_PAGEOFF12, False),
                Relocation(8, "_main", spec.ARM64_RELOC_BRANCH26, True),
            ),
        ),
        Section(
            sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS, align_log2=3,
            data=b"\0" * 8, symbols=(TextSymbol("_other", 0),),
        ),
    ], undefined=["_main"])
    return main, helper


# The final link checks its imports against the libSystem of the host.
@pytest.mark.pcc_gate(platforms=("darwin",))
def test_macho_text_links_identically_without_individual_records(monkeypatch):
    lend_system_library(monkeypatch)
    main, helper = _mixed_text_inputs()
    expected = link_executable([_macho(main), _macho(helper)])
    cases = (
        [_macho(main), _macho(helper)],
        [_packed(main), _macho(helper)],
        [_macho(main), _packed(helper)],
    )
    calls = _count_full_validations(monkeypatch)
    for inputs in cases:
        assert link_executable(inputs, _consume_inputs=True, _direct_source_view=True) == expected
    assert calls == []


def test_macho_text_keeps_rows_symbols_and_order():
    main, helper = _mixed_text_inputs()
    inputs = [_macho(main), _macho(helper)]
    expected = link_relocatable_native(inputs, _source_view=True, _final_executable=True)
    actual = link_relocatable_native(
        list(inputs), _consume_inputs=True, _source_view=True, _final_executable=True,
    )
    assert expected._text_runs == {}
    assert actual.sections() == expected.sections()
    assert actual.symbols() == expected.symbols()
    assert actual._payloads == expected._payloads
    assert actual._raw_relocations == expected._raw_relocations
    runs = actual._ordered_text_runs(actual.sections()[0], actual._raw_relocations[0])
    assert actual._text_run_indices(runs) == expected.compact_relocation_index_list(
        expected.sections()[0], ordered=True,
    )


def _rows(*rows) -> bytes:
    import struct
    return b"".join(struct.pack("<II", offset, shape << 24 | symbol) for offset, shape, symbol in rows)


def test_macho_text_proof_accepts_only_the_packed_contract():
    prove = native_object_module.ordered_macho_text_targets
    good = _rows((8, 0x2D, 1), (4, 0x4C, 0), (0, 0x3D, 0))
    assert prove(good, 0, 3, 12, 2) == {0, 1}
    assert prove(b"\0" * 8 + good, 8, 3, 12, 2) == {0, 1}
    for rows, size, symbols in (
        (good, 8, 2),                                        # past the payload
        (good, 12, 1),                                       # unknown symbol
        (_rows((0, 0x2D, 0), (4, 0x2D, 0)), 8, 1),           # ascending
        (_rows((4, 0x2D, 0), (4, 0x2D, 0)), 8, 1),           # repeated
        (_rows((4, 0x2D, 0), (2, 0x2D, 0)), 8, 1),           # off the grid
        (_rows((4, 0x25, 0)), 8, 1),                         # section target
        (_rows((4, 0xA4, 1), (4, 0x3D, 0)), 8, 1),           # ADDEND companion
        (_rows((4, 0x2C, 0)), 8, 1),                         # wrong pcrel
        (_rows((0, 0x0E, 0)), 8, 1),                         # data pointer
        (_rows((0xFFFFFFFC, 0x2D, 0)), 8, 1),
    ):
        assert prove(rows, 0, len(rows) // 8, size, symbols) is None
    assert prove(good, 0, 4, 12, 2) is None
    assert prove(good, 0, 0, 12, 2) is None


def test_macho_text_with_an_addend_uses_the_ordinary_merge():
    source = NativeObject.from_sections([
        Section(
            sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS, align_log2=2,
            data=bytes.fromhex("0000009000000091") + _RET, symbols=(TextSymbol("_main", 0),),
            relocations=(
                Relocation(0, "_value", spec.ARM64_RELOC_PAGE21, True, addend=4),
                Relocation(4, "_value", spec.ARM64_RELOC_PAGEOFF12, False, addend=4),
            ),
        ),
        Section(
            sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS, align_log2=3,
            data=b"\0" * 8, symbols=(TextSymbol("_value", 0),),
        ),
    ])
    expected = link_executable([_macho(source)])
    view = link_relocatable_native(
        [_macho(source)], _consume_inputs=True, _source_view=True, _final_executable=True,
    )
    assert view._text_runs == {}
    assert link_executable([_macho(source)], _consume_inputs=True, _direct_source_view=True) == expected


def test_host_text_pass_leaves_unusual_rows_to_the_general_loop():
    import struct
    from pcc.backend.macho_exec import LinkError, _pageoff12
    from pcc.backend.macho_host_text import apply_defined_text_rows

    ldr = 0xF9400000
    data = bytearray(struct.pack("<5I", 0x94000000, 0x94000000, 0x94000000, ldr, 0x94000000))
    shapes = (2, 2, 2, 4, 2)
    symbols = (0, 1, 2, 3, 4)
    rows = b"".join(struct.pack("<III", i * 4, symbols[i], shapes[i] << 24) for i in range(5))
    # in range, undefined, out of branch reach, misaligned load, misaligned branch
    targets = [0x1010, None, 0x1000 + (1 << 28), 0x2004, 0x1002]
    before = bytes(data)
    assert apply_defined_text_rows(rows, data, 0x1000, targets, _pageoff12, LinkError) == [1, 2, 3, 4]
    assert struct.unpack_from("<I", data)[0] == 0x94000004
    assert data[4:] == before[4:]
    data.append(0)  # every view was released

    # With stub addresses a call to an import is ordinary too; a GOT load of a
    # defined symbol relaxes to its address, one of an import stays.
    data = bytearray(struct.pack("<5I", 0x94000000, 0x90000001, 0xF9400022, 0x90000001, 0xF9400022))
    rows = b"".join(struct.pack("<III", i * 4, symbol, kind << 24)
                    for i, (symbol, kind) in enumerate(((1, 2), (0, 5), (0, 6), (1, 5), (1, 6))))
    assert apply_defined_text_rows(
        rows, data, 0x1000, [0x5678, None], _pageoff12, LinkError, stubs=[None, 0x2000]) == [3, 4]
    assert struct.unpack("<5I", data) == (
        0x94000400, 0x90000021, 0x9119E022, 0x90000001, 0xF9400022)



def test_rows_left_over_keep_the_general_order():
    from types import SimpleNamespace
    from pcc.backend.macho_host_text import in_run_order
    from pcc.backend.native_object import OwnedMergedSourceView

    runs = ((0, 3), (3, 0), (3, 4), (7, 2))
    order = OwnedMergedSourceView._text_run_indices(SimpleNamespace(), runs)
    assert order == [7, 8, 3, 4, 5, 6, 0, 1, 2]
    for left in ([], [0, 2, 3, 6, 8], list(range(9))):
        assert in_run_order(left, runs) == [row for row in order if row in left]


_MACHO_ROW_PROGRAM = '''
import struct
from typing import cast
from pcc import i64
from pcc.extern import c_int64, c_ptr, extern, c_obj
from pcc.unsafe import (
    abi_constant, calloc, free, int_to_ptr, load_i8, load_i32, malloc, null, ptr_is_null,
    ptr_to_int, store_i8, store_i32,
)

class NativeObjectError(Exception):
    pass

_py_bytes_new: "extern" = extern("py_bytes_new", (c_ptr, c_int64), c_obj)

@AVAILABLE@
_NATIVE_PAYLOAD_READS = _native_payload_reads_available()
_ORDERED_MACHO_TEXT_SHAPES = frozenset((0x2D, 0x3D, 0x4C, 0x5D, 0x6C))

@MARK@
@PROVE@
@CLEAR@
@ROWS@
@PROJECT@
def show(rows, size, symbols):
    data = b"".join([struct.pack("<II", row[0], row[1] << 24 | row[2]) for row in rows])
    found = ordered_macho_text_targets(b"pad!" + data, 4, len(rows), size, symbols)
    print(None if found is None else sorted(found))
    if found is not None:
        names = ["_n" + str(index) for index in range(symbols)]
        numbers = {name: 0x90000000 + index for index, name in enumerate(names)}
        print(_project_ordered_macho_rows(b"pad!" + data, 4, len(rows), 0x7FFFFF00, names, numbers).hex())

show([(16, 0x2D, 1), (12, 0x6C, 4), (8, 0x5D, 4), (4, 0x4C, 0), (0, 0x3D, 0)], 20, 5)
show([(8, 0x2D, 1)], 8, 2)
show([(4, 0x2D, 2)], 8, 2)
show([(0, 0x2D, 0), (4, 0x2D, 0)], 8, 1)
show([(4, 0x2D, 0), (4, 0x2D, 0)], 8, 1)
show([(4, 0x2D, 0), (2, 0x2D, 0)], 8, 1)
show([(4, 0xA4, 0), (4, 0x3D, 0)], 8, 1)
show([(4, 0x2C, 0)], 8, 1)
show([(0xFFFFFFFC, 0x2D, 0)], 8, 1)
'''


@pytest.mark.integration
def test_native_macho_row_kernels_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    import inspect
    import subprocess
    import sys

    program = _MACHO_ROW_PROGRAM
    for marker, function in (
        ("@AVAILABLE@", native_object_module._native_payload_reads_available),
        ("@MARK@", native_object_module._mark_ordered_macho_rows),
        ("@CLEAR@", native_object_module._clear_words),
        ("@ROWS@", native_object_module._project_resolved_macho_rows),
        ("@PROVE@", native_object_module.ordered_macho_text_targets),
        ("@PROJECT@", native_object_module._project_ordered_macho_rows),
    ):
        program = program.replace(marker, inspect.getsource(function))
    source = tmp_path / "macho_rows.py"
    source.write_text(program, encoding="utf-8")
    output = tmp_path / "macho_rows"
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, check=True)
    assert reference.stdout.startswith("[0, 1, 4]\n")
    assert reference.stdout.count("None\n") == 8
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on")
    result = subprocess.run([str(output)], capture_output=True, text=True, check=True)
    assert result.stdout == reference.stdout
    assert result.stderr == ""


_NATIVE_PATCH_PROGRAM = '''
import struct
import sys
from typing import cast
from pcc import i64
from pcc.extern import c_int64, c_obj, c_ptr, extern
from pcc.unsafe import (
    abi_constant, calloc, free, int_to_ptr, load_i8, load_i32, load_i64, load_ptr,
    malloc, null, ptr_is_null, ptr_to_int, store_i8, store_i32, store_i64,
)

class LinkError(Exception):
    pass

class spec:
    ARM64_RELOC_BRANCH26 = 2
    ARM64_RELOC_GOT_LOAD_PAGE21 = 5
    ARM64_RELOC_GOT_LOAD_PAGEOFF12 = 6
    N_EXT = 1
    N_PEXT = 0x10
    N_SECT = 0xE
    NLIST_64_STRUCT = struct.Struct("<IBBHQ")

class Out:
    def __init__(self, data):
        self.data = data

TEXT_BASE = 0x100000000
_py_bytes_new: "extern" = extern("py_bytes_new", (c_ptr, c_int64), c_obj)

@FUNCTIONS@
def parse(field):
    result = {}
    for item in field.split(","):
        name, value = item.split("=")
        result[name] = int(value)
    return result

def main():
    fields = open(sys.argv[1]).read().split("\\n")
    rows = bytes.fromhex(fields[0])
    data = bytearray(bytes.fromhex(fields[1]))
    names = fields[2].split(",")
    addresses = parse(fields[3])
    stubs = parse(fields[4])
    targets = _native_address_table(names, addresses)
    stub_table = _native_address_table(names, stubs)
    count = len(rows) // 12
    # Two runs: the later one is visited first.
    left = _apply_native_text_rows(
        rows, ((0, count // 3), (count // 3, count - count // 3)),
        data, 0x100004000, targets, stub_table)
    print(left)
    print(bytes(data).hex())
    try:
        _apply_native_text_rows(rows, ((0, count + 1),), data, 0, targets, stub_table)
    except LinkError as error:
        print(error)

    relocated = set()
    code = set()
    branches = set()
    _classify_native_rows(rows, names, set(stubs), relocated, code, branches)
    print(sorted(relocated), sorted(code), sorted(branches))
    symbols = [{"n_sect": i % 7} for i in range(len(names))]
    counts = [0] * 7
    _classify_native_rows(rows, names, set(stubs), relocated, code, branches, symbols, counts)
    print(counts)
    private = [(names[i], 0x0E, i % 7, 0, 0) for i in range(len(names))]
    private_counts = [0] * 7
    _classify_native_rows(rows, names, set(stubs), relocated, code, branches, private, private_counts, 2)
    print(private_counts == counts)
    try:
        _classify_native_rows(rows, names[:3], set(stubs), relocated, code, branches)
    except LinkError as error:
        print(error)

    pointers = bytes.fromhex(fields[5])
    out = Out(bytearray(struct.pack("<4q", 0, 24, -8, 1 << 40)))
    sites = []
    print(_apply_native_data_pointers(pointers, [2, 0, 1], out, targets, sites))
    print([(site[0] is out, site[1], site[2]) for site in sites])
    print(bytes(out.data).hex())
    before = bytes(out.data)
    for position in range(0, 12):
        wrong = bytearray(pointers)
        wrong[12 + position] ^= 0x80
        if position < 8 and position not in (3, 7):
            continue
        print(_apply_native_data_pointers(bytes(wrong), [2, 0, 1], out, targets, sites))
    print(len(sites), bytes(out.data) == before)

    text = Out(bytearray(4))
    ordered = []
    for index, name in enumerate(names[:4]):
        ordered.append((name, {"n_type": (0x0E, 0x0F, 0x1F, 0x1E)[index], "n_sect": 1 + index % 2}))
    sections = {1: (text, 0), 2: (out, 0)}
    print(_defined_nlist_rows(
        ordered, {name: 0xFFFFFFF0 + index for index, name in enumerate(names)},
        sections, {id(text): 200, id(out): 3}, addresses).hex())
    print([item[0] for item in _in_address_order(ordered, [2, 1], addresses)])
    compact = [(name, (name, sym["n_type"], sym["n_sect"], 0, 0)) for name, sym in ordered]
    print(_defined_nlist_rows(
        compact, {name: 0xFFFFFFF0 + index for index, name in enumerate(names)},
        sections, {id(text): 200, id(out): 3}, addresses, 1, 2).hex())
    print([item[0] for item in _in_address_order(compact, [2, 1], addresses, 2)])

main()
'''


@pytest.mark.integration
def test_native_text_patches_match_the_host_pass(tmp_path, pcc_runtime_archive, python_program_compiler):
    import inspect
    import random
    import struct
    import subprocess
    from pcc.backend import macho_exec
    from pcc.backend.macho_host_text import apply_defined_text_rows

    base = 0x100004000
    chooser = random.Random(20261223)
    names = ["_s" + str(index) for index in range(40)]
    addresses, stubs = {}, {}
    for index, name in enumerate(names[:36]):  # the last four are imports
        addresses[name] = base + chooser.randrange(1 << 26) * 4 + (index % 5 == 0) * 2
    addresses[names[1]] = base + (1 << 29)  # beyond branch reach
    for index, name in enumerate(names[36:39]):  # the last import has no stub
        stubs[name] = base + 0x3000 + index * 12
    stubs[names[38]] = base + (1 << 29)
    # add; byte, half, word, doubleword and Q loads and stores
    loads = (0x91000000, 0x39400000, 0x79400000, 0xB9400000, 0xF9400000,
             0x3DC00000, 0x3D800000, 0xF9000000, 0xBD400000, 0xFD400000)
    words, packed = [], []
    for index in range(3000):
        kind = chooser.choice((2, 2, 3, 4, 4, 5, 6))
        opcode = {2: 0x94000000, 3: 0x90000000, 5: 0x90000000, 6: 0xF9400000}.get(kind)
        words.append((chooser.choice(loads) if kind == 4 else opcode) | chooser.randrange(1024))
        packed.append((index * 4, chooser.randrange(40), kind << 24 | 0x10000))
    rows = b"".join(struct.pack("<III", *row) for row in packed)
    payload = struct.pack("<3000I", *words)

    expected = bytearray(payload)
    left = apply_defined_text_rows(
        rows, expected, base, [addresses.get(name) for name in names],
        macho_exec._pageoff12, macho_exec.LinkError, stubs=[stubs.get(name) for name in names])
    assert 0 < len(left) < 3000 and bytes(expected) != payload
    kinds_left = {packed[index][2] >> 24 for index in left}
    assert kinds_left == {2, 3, 4, 5, 6}
    # The relaxed GOT rows are what the general loop writes for them.
    for index, (offset, symbol, shape) in enumerate(packed):
        if index in left or shape >> 24 not in (5, 6):
            continue
        target = addresses[names[symbol]]
        if shape >> 24 == 5:
            word = macho_exec._adrp_imm(words[index], (target >> 12) - (base + offset >> 12))
        else:
            word = 0x91000000 | (target & 0xFFF) << 10 | words[index] & 0x3FF
        assert struct.unpack_from("<I", expected, offset)[0] == word

    program = _NATIVE_PATCH_PROGRAM.replace("@FUNCTIONS@", "\n\n".join(
        (inspect.getsource(macho_exec._native_patch_words_available)
         + "\n_NATIVE_PATCH_WORDS = _native_patch_words_available()\n",
         *(inspect.getsource(function) for function in (
             macho_exec._write_patch_u64, macho_exec._patch_native_text_run,
             macho_exec._native_address_table, macho_exec._native_patch_target,
             macho_exec._apply_native_text_rows, macho_exec._apply_native_data_pointers,
             macho_exec._mark_native_row_symbols, macho_exec._next_native_flag,
             macho_exec._classify_native_rows, macho_exec._in_address_order,
             macho_exec._defined_nlist_rows)))))
    source = tmp_path / "patch_rows.py"
    source.write_text(program, encoding="utf-8")
    pointer_rows = [(8, 3, 0x00010300), (16, 4, 0x00010300), (24, 5, 0x00010300)]
    case = tmp_path / "case.txt"
    case.write_text("\n".join((
        rows.hex(), payload.hex(), ",".join(names),
        ",".join(name + "=" + str(value) for name, value in addresses.items()),
        ",".join(name + "=" + str(value) for name, value in stubs.items()),
        b"".join(struct.pack("<III", *row) for row in pointer_rows).hex(),
    )), encoding="utf-8")
    output = tmp_path / "patch_rows"
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on")
    result = subprocess.run([str(output), str(case)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr

    ordered = [index for index in left if index >= 1000] + [index for index in left if index < 1000]
    used = {}
    for _offset, symbol, shape in packed:
        used.setdefault(names[symbol], set()).add(shape >> 24)
    referenced = sorted(name for name in used if name in stubs)
    fields = [0, 24, -8, 1 << 40]
    sites = []
    for offset, symbol, _shape in (pointer_rows[2], pointer_rows[0], pointer_rows[1]):
        fields[offset // 8] += addresses[names[symbol]] - macho_exec.TEXT_BASE
        sites.append((True, offset, fields[offset // 8]))
    types = (0x0E, 0x0F, 0x1F, 0x1E)
    nlist = b"".join(
        struct.pack("<IBBHQ", 0xFFFFFFF0 + index, types[index], (200, 3)[index % 2], 0,
                    addresses[names[index]]) for index in range(4))
    in_order = sorted(names[:4], key=lambda name: addresses[name])
    assert result.stdout.splitlines() == [
        str(ordered), expected.hex(), "text relocation run is outside its rows",
        " ".join((str(referenced),
                  str(sorted(name for name in referenced if used[name] & {2, 5, 6})),
                  str(sorted(name for name in used if 2 in used[name])))),
        str([sum(1 for _, symbol, shape in packed if shape >> 24 == 2 and symbol % 7 == i)
             for i in range(7)]),
        "True", "relocation names a symbol outside the merged object",
        "True", str(sites), struct.pack("<4q", *fields).hex(),
        *["False"] * 6, "3 True", nlist.hex(), str(in_order),
        nlist.hex(), str(in_order),
    ]


def test_native_text_patches_decline_on_a_host():
    from pcc.backend import macho_exec

    assert not macho_exec._native_patch_target(bytes(12), bytearray(4))


def test_symbols_are_listed_by_address_then_name():
    from pcc.backend import macho_exec

    def order(rows, sections):
        items = [(name, {"n_sect": section}) for name, section, _address in rows]
        listed = macho_exec._in_address_order(
            items, sections, {name: address for name, _section, address in rows})
        return [name for name, _symbol in listed]

    rows = [("_b", 1, 80), ("_a", 1, 96), ("_d", 2, 16), ("_c", 2, 32)]
    assert order(rows, [2, 1]) == ["_d", "_c", "_b", "_a"]
    # Equal addresses fall back to the name, unsorted input to a real sort.
    assert order([("_z", 1, 8), ("_y", 1, 8), ("_x", 1, 0)], [1]) == ["_x", "_y", "_z"]
    # A section's end label may equal the next section's start.
    assert order([("_end", 1, 16), ("_begin", 2, 16)], [1, 2]) == ["_begin", "_end"]
    assert order([], [1]) == []


def test_only_relocated_temporaries_are_tracked_and_kept():
    from pcc.backend import macho_link

    source = NativeObject.from_sections([
        Section(
            sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS, align_log2=2,
            data=_BL_PLACEHOLDER + _RET + _RET,
            symbols=(TextSymbol("_main", 0), TextSymbol("Lused", 4, external=False),
                     TextSymbol("ltmp9", 8, external=False)),
            relocations=(Relocation(0, "Lused", spec.ARM64_RELOC_BRANCH26, True),),
        ),
    ])
    parsed = macho_link._inspect_link_input((0, _macho(source)))
    assert {parsed.symbols[index]["name"] for index in parsed.relocation_target_indices} == {"Lused"}
    view = link_relocatable_native(
        [_macho(source)], _consume_inputs=True, _source_view=True, _final_executable=True)
    assert {symbol["name"] for symbol in view.symbols()} == {"_main", "Lused"}
