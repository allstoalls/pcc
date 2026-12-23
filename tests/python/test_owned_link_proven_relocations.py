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


def test_macho_text_links_identically_without_individual_records(monkeypatch):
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
from pcc.unsafe import (
    abi_constant, free, int_to_ptr, load_i8, load_i32, load_i64, load_ptr,
    malloc, null, ptr_is_null, ptr_to_int, store_i32, store_i64,
)

class LinkError(Exception):
    pass

@AVAILABLE@
_NATIVE_PATCH_WORDS = _native_patch_words_available()

@APPLY@
def main():
    fields = open(sys.argv[1]).read().split("\\n")
    rows = bytes.fromhex(fields[0])
    data = bytearray(bytes.fromhex(fields[1]))
    names = fields[2].split(",")
    addresses = {}
    for item in fields[3].split(","):
        name, value = item.split("=")
        addresses[name] = int(value)
    count = len(rows) // 12
    # Two runs: the later one is visited first.
    left = _apply_native_text_rows(
        rows, ((0, count // 3), (count // 3, count - count // 3)),
        data, 0x100004000, names, addresses)
    print(left)
    print(bytes(data).hex())
    try:
        _apply_native_text_rows(rows, ((0, count + 1),), data, 0, names, addresses)
    except LinkError as error:
        print(error)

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
    addresses = {}
    for index, name in enumerate(names[:36]):  # the last four are imports
        addresses[name] = base + chooser.randrange(1 << 26) * 4 + (index % 5 == 0) * 2
    addresses[names[1]] = base + (1 << 29)  # beyond branch reach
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
        macho_exec._pageoff12, macho_exec.LinkError)
    assert 0 < len(left) < 3000 and bytes(expected) != payload
    kinds_left = {packed[index][2] >> 24 for index in left}
    assert kinds_left == {2, 3, 4, 5, 6}

    program = _NATIVE_PATCH_PROGRAM
    for marker, function in (
        ("@AVAILABLE@", macho_exec._native_patch_words_available),
        ("@APPLY@", macho_exec._apply_native_text_rows),
    ):
        program = program.replace(marker, inspect.getsource(function))
    source = tmp_path / "patch_rows.py"
    source.write_text(program, encoding="utf-8")
    case = tmp_path / "case.txt"
    case.write_text("\n".join((
        rows.hex(), payload.hex(), ",".join(names),
        ",".join(name + "=" + str(value) for name, value in addresses.items()))), encoding="utf-8")
    output = tmp_path / "patch_rows"
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on")
    result = subprocess.run([str(output), str(case)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    ordered = [index for index in left if index >= 1000] + [index for index in left if index < 1000]
    assert result.stdout.splitlines() == [
        str(ordered), expected.hex(), "text relocation run is outside its rows"]


def test_native_text_patches_decline_on_a_host():
    from pcc.backend import macho_exec

    data = bytearray(4)
    assert macho_exec._apply_native_text_rows(bytes(12), ((0, 1),), data, 0, ["_x"], {"_x": 0}) is None
    assert data == bytearray(4)
