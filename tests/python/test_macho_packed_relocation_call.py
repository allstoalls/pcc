"""Packed link rows keep their nine-field contract without keyword binding."""

from dataclasses import fields, replace
import struct

import pytest

from pcc.backend import macho_link as link, macho_spec as spec
from pcc.backend.macho_obj import (
    DATA_SECTION_FLAGS,
    TEXT_SECTION_FLAGS,
    Relocation,
    Section,
    TextSymbol,
    emit_object,
)
from pcc.backend.native_object import (
    NativeObjectError,
    decode_packed_native_object,
    encode_native_object_from_sections,
)


_FIELDS = (
    "offset", "symbol", "type", "pcrel", "length", "addend", "section",
    "minuend", "target_offset",
)
_ORDERS = (
    (1, (0, 1, 2, 3, 4, 5, 6)),
    (-1, (6, 5, 4, 3, 2, 1, 0)),
    (0, (2, 6, 0, 4, 1, 5, 3)),
)


def _packed_input(indices=_ORDERS[0][1]):
    text = Section(
        "__text", "__TEXT", bytes.fromhex("40058052c0035fd6"), 2,
        TEXT_SECTION_FLAGS,
        (TextSymbol("_base", 0, False), TextSymbol("_target", 4, False)),
    )
    rows = (
        Relocation(0, "_base", spec.ARM64_RELOC_UNSIGNED, False, 3),
        Relocation(8, "_base", spec.ARM64_RELOC_PAGE21, True, 2, 7),
        Relocation(12, "_target", spec.ARM64_RELOC_PAGEOFF12, False, 2, 0x7FFFFF),
        Relocation(16, "_base", spec.ARM64_RELOC_SUBTRACTOR, False, 3,
                   minuend="_target"),
        Relocation(24, "", spec.ARM64_RELOC_UNSIGNED, False, 3,
                   section=("__TEXT", "__text"), target_offset=4),
        Relocation(32, "", spec.ARM64_RELOC_UNSIGNED, False, 3,
                   section=("__TEXT", "__text")),
        Relocation(40, "_external", spec.ARM64_RELOC_UNSIGNED, False, 3),
    )
    data = Section(
        "__data", "__DATA", b"\0" * 48, 3, DATA_SECTION_FLAGS,
        relocations=tuple(rows[index] for index in indices),
    )
    encoded = encode_native_object_from_sections([text, data], undefined=["_external"])
    return text, data, decode_packed_native_object(encoded)


@pytest.mark.parametrize("order,indices", _ORDERS, ids=["ascending", "descending", "mixed"])
@pytest.mark.parametrize("cached_names", [False, True], ids=["resolve", "cached"])
def test_packed_rows_use_positional_fields_and_preserve_macho_bytes(
    monkeypatch, order, indices, cached_names,
):
    text, data, packed = _packed_input(indices)
    assert packed.sections[1].relocation_order == order
    assert tuple(field.name for field in fields(Relocation)) == _FIELDS
    before = tuple(packed.decoded_relocations(1))
    rename = {"_base": "_base_copy", "_target": "_target_copy"}
    symbol_names = (
        [rename.get(symbol.name, symbol.name) for symbol in packed.symbols]
        if cached_names else None
    )
    bias = 16
    expected = [
        replace(
            row, offset=row.offset + bias,
            symbol=rename.get(row.symbol, row.symbol),
            minuend=rename.get(row.minuend, row.minuend),
        )
        for row in sorted(data.relocations, key=lambda row: row.offset, reverse=True)
    ]
    calls = []

    def positional_record(*args, **kwargs):
        assert kwargs == {}
        assert len(args) == 9
        row = Relocation(*args)
        assert all(getattr(row, name) is value for name, value in zip(_FIELDS, args))
        calls.append(row)
        return row

    monkeypatch.setattr(link, "new_relocation", positional_record)
    actual = link._read_relocations(
        packed, packed.sections[1], packed.symbols, rename,
        offset_bias=bias, symbol_names=symbol_names,
    )
    assert actual == expected == calls
    assert all(type(row) is Relocation for row in actual)
    assert len({id(row) for row in actual}) == len(actual)
    assert tuple(packed.decoded_relocations(1)) == before
    assert [row.offset for row in data.relocations] == [
        (0, 8, 12, 16, 24, 32, 40)[index] for index in indices
    ]

    output_text = replace(text, symbols=tuple(
        replace(symbol, name=rename[symbol.name]) for symbol in text.symbols
    ))
    output_data = replace(data, data=b"\0" * bias + data.data)
    actual_bytes = emit_object(
        [output_text, replace(output_data, relocations=tuple(actual))],
        undefined=["_external"],
    )
    expected_bytes = emit_object(
        [output_text, replace(output_data, relocations=tuple(expected))],
        undefined=["_external"],
    )
    assert actual_bytes == expected_bytes
    parsed = spec.parse_object(actual_bytes)
    assert len(parsed.relocations(parsed.sections()[1])) == 10


def test_packed_name_failure_precedes_bias_and_record_construction(monkeypatch):
    _text, _data, packed = _packed_input()
    events = []

    class Names:
        def __len__(self):
            return len(packed.symbols)

        def __getitem__(self, index):
            events.append(("name", index))
            raise LookupError("name lookup first")

    class Bias:
        def __radd__(self, value):
            pytest.fail("offset bias evaluated before name resolution")

    def unexpected_record(*args, **kwargs):
        pytest.fail("record constructed before name resolution")

    monkeypatch.setattr(link, "new_relocation", unexpected_record)
    with pytest.raises(LookupError, match="name lookup first"):
        link._read_relocations(
            packed, packed.sections[1], packed.symbols, {},
            offset_bias=Bias(), symbol_names=Names(),
        )
    assert len(events) == 1


def test_packed_decode_rejects_pcrel_before_symbol_index_and_construction(monkeypatch):
    _text, _data, packed = _packed_input()
    malformed = bytearray(packed.encoded)
    start = packed.sections[1].relocation_offset
    struct.pack_into("<I", malformed, start + 8, 0xFFFFFFFE)
    malformed[start + 16] = 2

    def unexpected_record(*args, **kwargs):
        pytest.fail("record constructed from rejected packed bytes")

    monkeypatch.setattr(link, "new_relocation", unexpected_record)
    with pytest.raises(NativeObjectError, match="relocation pcrel byte is not boolean"):
        decode_packed_native_object(bytes(malformed))


def _spy_packed_records(monkeypatch):
    kernel = link._packed_relocation_records
    seen = []

    def spy(*args):
        result = kernel(*args)
        seen.append(result)
        return result

    monkeypatch.setattr(link, "_packed_relocation_records", spy)
    return seen


@pytest.mark.parametrize("order,indices", _ORDERS, ids=["ascending", "descending", "mixed"])
def test_packed_record_kernel_matches_the_reference_loop(monkeypatch, order, indices):
    # The kernel reads each wire record in place; its records equal the
    # reference loop's, in the same descending-offset link order.
    _text, _data, packed = _packed_input(indices)
    section = packed.sections[1]
    assert section.relocation_order == order
    rename = {"_base": "_base_copy"}
    seen = _spy_packed_records(monkeypatch)
    actual = link._read_relocations(packed, section, packed.symbols, rename, offset_bias=24)
    assert len(seen) == 1 and seen[0] is actual
    monkeypatch.setattr(link, "_packed_relocation_records", lambda *args: None)
    reference = link._read_relocations(packed, section, packed.symbols, rename, offset_bias=24)
    assert actual == reference
    assert [row.offset for row in actual] == [64, 56, 48, 40, 36, 32, 24]
    assert [row.section for row in actual].count(("__TEXT", "__text")) == 2


@pytest.mark.parametrize("field,value,error,match", [
    (8, 99, link.LinkError, "names symbol index 99"),
    (8, 0xFFFFFFFF, AssertionError, None),
    (28, 9, IndexError, None),
    (32, 77, link.LinkError, "minuend relocation names symbol index 77"),
], ids=["symbol-range", "symbol-missing", "section-range", "minuend-range"])
def test_packed_record_kernel_defers_unproven_rows_to_the_reference(
    monkeypatch, field, value, error, match,
):
    # Rows outside the kernel's proven shape replay through the reference
    # loop, which keeps its own diagnostics for them.
    _text, _data, packed = _packed_input()
    section = packed.sections[1]
    malformed = bytearray(packed.encoded)
    struct.pack_into("<I", malformed, section.relocation_offset + field, value)
    unchecked = link.PackedNativeObject(bytes(malformed), packed.sections, packed.symbols)
    seen = _spy_packed_records(monkeypatch)
    with pytest.raises(error, match=match):
        link._read_relocations(unchecked, section, packed.symbols, {})
    assert seen == [None]


def test_packed_record_kernel_leaves_non_list_names_to_the_reference(monkeypatch):
    _text, _data, packed = _packed_input()
    seen = _spy_packed_records(monkeypatch)
    names = tuple(symbol.name for symbol in packed.symbols)
    rows = link._read_relocations(
        packed, packed.sections[1], packed.symbols, {}, symbol_names=names,
    )
    assert seen == [] and len(rows) == 7


def test_packed_record_kernel_lowers_to_integer_loads():
    # Host lowering of the actual module: the per-row loop reads fields with
    # integer cursors and constructs only the record, with no attribute
    # lookups, generic arithmetic or field tuple per row.
    from pathlib import Path

    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module
    from pcc.ir.optimization.ir_mutator import MutableModule

    path = Path(link.__file__)
    typed = infer_module(parse_and_lift(path.read_text(), str(path), "pcc.backend.macho_link"))
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="off")
    module = MutableModule.parse(str(codegen.generate(typed)))
    function = module.function("user_pcc_backend_macho_link__packed_relocation_records")
    assert function is not None and function.blocks
    calls = [
        instruction.text for block in function.blocks
        for instruction in block.instructions if instruction.opcode == "call"
    ]
    forbidden = (
        "@py_obj_add(", "@py_obj_sub(", "@py_obj_mul_slots(", "@py_obj_and(",
        "@py_obj_lt(", "@py_obj_gt(", "@py_obj_compare_builtin_rooted(",
        "@py_obj_inplace_op(", "@py_obj_getattr", "@py_obj_call_method",
        "@py_obj_load_method", "@py_obj_call_loaded_method", "@py_tuple_new(",
    )
    assert not [call for call in calls if any(op in call for op in forbidden)]


def test_packed_record_kernel_executes_natively(
    tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler,
):
    import inspect
    import os
    import subprocess

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    kernel = inspect.getsource(link._packed_relocation_records)
    source = tmp_path / "packed_relocation_records.py"
    source.write_text('''import struct
from pcc.unsafe import abi_constant, load_i8, load_i32, load_i64

_NATIVE_PAYLOAD_READS = True


def _relocation_fields_at(data, start):
    raise AssertionError("native rows read through the host unpacker")


def new_relocation(offset, symbol, relocation_type, pcrel, length, addend, section, minuend, target_offset):
    return (offset, symbol, relocation_type, pcrel, length, addend, section, minuend, target_offset)


''' + kernel + '''


def main():
    names = ["_a", "_b", "_c"]
    keys = (("__TEXT", "__text"), ("__DATA", "__data"))
    rows = [
        ((1 << 64) - 8, 0, 1, 1, 2, -5, 0xFFFFFFFF, 0xFFFFFFFF, -1),
        (16, 0xFFFFFFFF, 0, 0, 3, 0, 2, 0xFFFFFFFF, 12),
        (8, 1, 1, 0, 3, 0, 0xFFFFFFFF, 2, -1),
        (24, 0xFFFFFFFF, 0, 0, 3, 1 << 40, 1, 0xFFFFFFFF, -1),
    ]
    index = 0
    while index < 2000:
        rows.append((index * 4, index % 3, index % 11, index % 2, 2, index - 1000, 0xFFFFFFFF, 0xFFFFFFFF, -1))
        index += 1
    data = b"pad" + b"".join(struct.pack("<QIIBB2xqIIq", *row) for row in rows)
    count = len(rows)
    for order in (-1, 1, 0):
        storage = list(range(count))
        if order > 0:
            storage.reverse()
        elif order == 0:
            storage = sorted(range(count), key=lambda item: (item * 7919) % count)
        indices = storage if order == 0 else []
        actual = _packed_relocation_records(data, 3, count, order, indices, names, keys, 100)
        expected = []
        for item in storage:
            row = rows[item]
            section = None if row[6] == 0xFFFFFFFF else keys[row[6] - 1]
            symbol = "" if section is not None else names[row[1]]
            minuend = None if row[7] == 0xFFFFFFFF else names[row[7]]
            target_offset = None if row[8] == -1 else row[8]
            expected.append((row[0] + 100, symbol, row[2], row[3] != 0, row[4], row[5], section, minuend, target_offset))
        assert actual == expected, order
    rejected = _packed_relocation_records(data, 3, count, -1, [], ["_a"], keys, 0)
    assert rejected is None
    print("ok", count, actual[0][0], actual[-1][0])


main()
''')
    binary = tmp_path / "packed_relocation_records"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30, env=dict(os.environ))
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert result.stdout.split()[:2] == ["ok", "2004"]
