"""Version 3 runtime stack-map tables (stack-map step 1).

A merged version 2 table is transcoded into the compact runtime form for a
final executable. These tests check that the form preserves every frame's root
set, pc and exception/continuation fields, that the validators and scanners
accept it, and that malformed tables are refused.
"""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from pcc.backend import precise_stackmap as wire
from pcc.backend.precise_stackmap import (
    ARCH_AARCH64,
    ARCH_X86_64,
    LOCATION_MANAGED,
    LOCATION_OWNED,
    LOCATION_STACK_INDIRECT,
    NO_OFFSET,
    RECORD_HAS_EXCEPTION_EDGE,
    RECORD_SUSPENDED,
    SAFEPOINT_CALL,
    SAFEPOINT_CONTINUATION,
    SAFEPOINT_ENTRY,
    SAFEPOINT_EXCEPTION,
    SAFEPOINT_LOOP,
    FunctionStackMap,
    PreciseStackMap,
    PreciseStackMapError,
    SafepointRecord,
    StackMapLocation,
    decode_runtime_table,
    decode_stack_map,
    encode_stack_map,
    function_address_offsets,
    transcode_runtime_table,
    validate_runtime_table,
    validate_stack_map_payload,
)


def _slot(offset, owned=False, register=29):
    flags = LOCATION_MANAGED | (LOCATION_OWNED if owned else 0)
    return StackMapLocation(LOCATION_STACK_INDIRECT, flags, register=register, offset=offset)


def _map(arch=ARCH_AARCH64, register=29):
    shared = (_slot(-16, register=register), _slot(-24, owned=True, register=register))
    first = FunctionStackMap(
        function_id=11, function_address=0, code_size=200, frame_size=48,
        records=(
            SafepointRecord(1, 0, SAFEPOINT_ENTRY, ()),
            SafepointRecord(2, 20, SAFEPOINT_CALL, shared),
            SafepointRecord(3, 40, SAFEPOINT_LOOP, shared),
            SafepointRecord(
                4, 60, SAFEPOINT_EXCEPTION, (_slot(-8, register=register),),
                flags=RECORD_HAS_EXCEPTION_EDGE, exceptional_offset=120,
            ),
        ),
    )
    second = FunctionStackMap(
        function_id=29, function_address=0, code_size=96, frame_size=32,
        records=(
            SafepointRecord(5, 12, SAFEPOINT_CALL, shared),
            SafepointRecord(
                6, 44, SAFEPOINT_CONTINUATION, (_slot(-32, owned=True, register=register),),
                flags=RECORD_SUSPENDED, continuation_id=7,
            ),
        ),
    )
    return PreciseStackMap(arch=arch, functions=(first, second))


def _address_offsets(payload):
    decoded = decode_stack_map(payload, expected_arch=None, final_image=False)
    return tuple(zip((function.function_id for function in decoded.functions),
                     function_address_offsets(payload)))


@pytest.mark.parametrize("arch, register", [(ARCH_AARCH64, 29), (ARCH_X86_64, 6)])
def test_transcoding_preserves_every_frames_roots_and_fields(arch, register):
    value = _map(arch, register)
    payload = encode_stack_map(value)
    runtime, remapped = transcode_runtime_table(payload, _address_offsets(payload))
    functions = decode_runtime_table(runtime, expected_arch=arch)
    assert [function[0] for function in functions] == [11, 29]
    for original, (function_id, address, code_size, frame_size, records) in zip(value.functions, functions):
        assert (function_id, address, code_size, frame_size) == (
            original.function_id, 0, original.code_size, original.frame_size,
        )
        assert len(records) == len(original.records)
        for record, (pc, roots, kind, flags, exceptional, continuation) in zip(original.records, records):
            assert pc == record.instruction_offset
            assert roots == tuple((loc.offset, bool(loc.flags & LOCATION_OWNED)) for loc in record.locations)
            plain = record.kind in (SAFEPOINT_ENTRY, SAFEPOINT_LOOP, SAFEPOINT_CALL) and not record.flags
            assert kind == (0 if plain else record.kind)
            assert (flags, exceptional, continuation) == (
                record.flags, record.exceptional_offset, record.continuation_id,
            )
    # The address relocation still sits at function entry start + 8.
    assert remapped == tuple(zip((11, 29), function_address_offsets(runtime)))
    assert function_address_offsets(runtime) == (40 + 8, 40 + 32 + 8)


def test_runtime_table_is_smaller_and_deduplicates_live_sets():
    payload = encode_stack_map(_map())
    runtime, _remapped = transcode_runtime_table(payload, _address_offsets(payload))
    assert len(runtime) < len(payload)
    header = struct.unpack_from("<8sHBBIIIIIII", runtime, 0)
    function_count, record_count, live_sets, locations, rare = header[4:9]
    assert (function_count, record_count) == (2, 6)
    # (), shared, (-8,) and (-32 owned,): the shared pair is stored once.
    assert (live_sets, locations, rare) == (4, 4, 2)


def test_publication_validators_accept_a_final_runtime_table():
    payload = encode_stack_map(_map())
    runtime, remapped = transcode_runtime_table(payload, _address_offsets(payload))
    final = bytearray(runtime)
    for _function_id, offset in remapped:
        struct.pack_into("<Q", final, offset, 0x100004000 + offset)
    validate_stack_map_payload(bytes(final), expected_arch=ARCH_AARCH64, final_image=True)
    with pytest.raises(PreciseStackMapError, match="unresolved function address"):
        validate_stack_map_payload(runtime, expected_arch=ARCH_AARCH64, final_image=True)
    count, scanned, _start, _table = wire._scan_stack_map_payload(runtime)
    assert count == 2 and [fid for fid, _s, _e in scanned] == [11, 29]


def test_transcoding_refuses_a_location_the_runtime_form_cannot_carry():
    # Valid version 2 (stack-pointer relative), but not the frame-pointer
    # slot every producer emits.
    sp_root = _slot(-16, register=31)
    value = PreciseStackMap(arch=ARCH_AARCH64, functions=(FunctionStackMap(
        function_id=3, function_address=0, code_size=64, frame_size=16,
        records=(SafepointRecord(1, 8, SAFEPOINT_CALL, (sp_root,)),),
    ),))
    payload = encode_stack_map(value)
    with pytest.raises(PreciseStackMapError, match="managed frame-relative slots"):
        transcode_runtime_table(payload, _address_offsets(payload))


def _runtime():
    payload = encode_stack_map(_map())
    runtime, _remapped = transcode_runtime_table(payload, _address_offsets(payload))
    return bytearray(runtime)


def test_runtime_validator_refuses_malformed_tables():
    records_base = 40 + 2 * 32
    unordered = _runtime()
    struct.pack_into("<I", unordered, records_base + 8 * 2, 10)  # pc 40 -> 10 after 20
    with pytest.raises(PreciseStackMapError, match="invalid runtime safepoint record"):
        validate_runtime_table(bytes(unordered))
    bad_live_set = _runtime()
    struct.pack_into("<I", bad_live_set, records_base + 4, 99)
    with pytest.raises(PreciseStackMapError, match="invalid runtime safepoint record"):
        validate_runtime_table(bytes(bad_live_set))
    with pytest.raises(PreciseStackMapError, match="size disagrees"):
        validate_runtime_table(bytes(_runtime() + b"\0\0\0\0"))
    wrong_first = _runtime()
    struct.pack_into("<I", wrong_first, 40 + 32 + 24, 3)  # second function's first record
    with pytest.raises(PreciseStackMapError, match="invalid runtime function entry"):
        validate_runtime_table(bytes(wrong_first))


def test_format_policy_accepts_only_two_and_three(monkeypatch):
    monkeypatch.delenv(wire.PRECISE_STACKMAP_FORMAT_ENV, raising=False)
    assert wire.precise_stackmap_runtime_format() == 3
    monkeypatch.setenv(wire.PRECISE_STACKMAP_FORMAT_ENV, "2")
    assert wire.precise_stackmap_runtime_format() == 2
    monkeypatch.setenv(wire.PRECISE_STACKMAP_FORMAT_ENV, "3")
    assert wire.precise_stackmap_runtime_format() == 3
    monkeypatch.setenv(wire.PRECISE_STACKMAP_FORMAT_ENV, "4")
    with pytest.raises(PreciseStackMapError):
        wire.precise_stackmap_runtime_format()


@pytest.mark.parametrize("arch, register", [(ARCH_AARCH64, 29), (ARCH_X86_64, 6)])
def test_transcoding_matches_fixed_wire_bytes_and_requested_remap_order(arch, register):
    payload = encode_stack_map(_map(arch, register))
    offsets = _address_offsets(payload)
    runtime, remapped = transcode_runtime_table(payload, tuple(reversed(offsets)))
    # Independent wire oracle: all six sections, including both rare rows.
    expected = b"".join((
        struct.pack("<8sHBBIIIIIII", wire.MAGIC, 3, arch, 8, 2, 6, 4, 4, 2, 0, 0),
        struct.pack("<QQIIII", 11, 0, 200, 48, 0, 4),
        struct.pack("<QQIIII", 29, 0, 96, 32, 4, 2),
        *(struct.pack("<II", *row) for row in ((0, 0), (20, 1), (40, 1), (60, 2), (12, 1), (44, 3))),
        *(struct.pack("<II", *row) for row in ((0, 0), (0, 2), (2, 1), (3, 1))),
        *(struct.pack("<i", word) for word in (-16, -23, -8, -31)),
        struct.pack("<IBBHII", 3, SAFEPOINT_EXCEPTION, RECORD_HAS_EXCEPTION_EDGE, 0, 120, 0),
        struct.pack("<IBBHII", 5, SAFEPOINT_CONTINUATION, RECORD_SUSPENDED, 0, NO_OFFSET, 7),
    ))
    assert runtime == expected
    assert remapped == ((29, 80), (11, 48))
    assert type(runtime) is bytes


@pytest.mark.parametrize("record_count", (0, 64, 256))
def test_transcoding_allocates_once_at_the_exact_size_and_never_resizes(monkeypatch, record_count):
    roots = (_slot(-16), _slot(-24, owned=True))
    value = PreciseStackMap(arch=ARCH_AARCH64, functions=(FunctionStackMap(
        function_id=(1 << 64) - 1, function_address=(1 << 63) + 8,
        code_size=4 * record_count + 4, frame_size=32,
        records=tuple(SafepointRecord(i + 1, 4 * i, SAFEPOINT_CALL, roots)
                      for i in range(record_count)),
    ),))
    payload = encode_stack_map(value)
    offsets = _address_offsets(payload)
    allocations = []

    class FixedBuffer(bytearray):
        def __init__(self, size):
            assert type(size) is int
            super().__init__(size)
            allocations.append(self)

        def __iadd__(self, value):
            raise AssertionError("runtime table must not copy a growing prefix")

        def __setitem__(self, key, value):
            old_length = len(self)
            super().__setitem__(key, value)
            assert len(self) == old_length, "runtime table rows are written in place"

    monkeypatch.setattr(wire, "bytearray", FixedBuffer, raising=False)
    runtime, remapped = transcode_runtime_table(payload, offsets)
    assert len(allocations) == 1
    assert bytes(allocations[0]) == runtime
    assert remapped == (((1 << 64) - 1, 48),)
    decoded = decode_runtime_table(runtime)
    assert decoded[0][1] == (1 << 63) + 8
    assert len(decoded[0][4]) == record_count


def test_transcoding_empty_table_and_invalid_input_before_output_allocation(monkeypatch):
    empty = struct.pack("<8sHBBIII", wire.MAGIC, 2, ARCH_AARCH64, 8, 0, 0, 0)
    runtime, offsets = transcode_runtime_table(empty, ())
    assert runtime == struct.pack("<8sHBBIIIIIII", wire.MAGIC, 3, ARCH_AARCH64, 8, 0, 0, 0, 0, 0, 0, 0)
    assert offsets == ()

    def forbidden_output(*args):
        raise AssertionError("invalid input must be rejected before output allocation")

    monkeypatch.setattr(wire, "bytearray", forbidden_output, raising=False)
    with pytest.raises(PreciseStackMapError, match="stack-map header"):
        transcode_runtime_table(empty[:10], ())
    with pytest.raises(PreciseStackMapError, match="version 2"):
        transcode_runtime_table(runtime, ())
    with pytest.raises(PreciseStackMapError, match="size disagrees"):
        transcode_runtime_table(empty + b"\0", ())


def test_actual_transcoder_ir_writes_rows_with_native_stores(tmp_path):
    # Host lowering of the actual complete source module, not a rewritten
    # serializer toy. This checks dispatch, not native execution or timing.
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module
    from pcc.ir.optimization.ir_mutator import MutableModule

    path = Path(wire.__file__)
    owner = "pcc.backend.precise_stackmap"
    typed = infer_module(parse_and_lift(path.read_text(), str(path), owner))
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="off")
    text = str(codegen.generate(typed))
    module = MutableModule.parse(text)
    function = module.function("user_pcc_backend_precise_stackmap_transcode_runtime_table")
    assert function is not None and function.blocks
    assert all(block.terminator is not None and block.terminator.is_terminator()
               for block in function.blocks)
    instructions = [instruction for block in function.blocks for instruction in block.instructions]
    assert any(instruction.opcode == "ret" for instruction in instructions)
    body = "\n".join(instruction.text for instruction in instructions)
    (tmp_path / "transcode_runtime_table.body.ll").write_text(body)
    assert "strict.nolib.stub" not in body
    calls = [instruction.text for instruction in instructions if instruction.opcode == "call"]
    assert not any(
        "@py_bytearray_set_slice(" in call or "@py_obj_set_slice(" in call
        or "@py_bytes_concat(" in call or "@py_bytearray_extend(" in call
        for call in calls
    )
    assert any("@py_bytes_from_obj(" in call for call in calls)
    # Function rows two words after three doublewords, records two words,
    # rare rows four, live sets two, location words one.
    stores = [
        instruction.text for instruction in instructions
        if instruction.opcode == "store" and instruction.text.lstrip().startswith("store i32")
        and "%unsafe.addr" in instruction.text
    ]
    assert len(stores) == 11, stores
    # Cursors, counts and keys are integers, not generic objects: a run-time
    # struct size or an unpacked tuple field would make every record step a
    # generic compare and in-place add.
    assert not any(
        "@py_obj_compare_builtin_rooted(" in call or "@py_obj_inplace_op(" in call
        for call in calls
    )


def test_transcoder_row_width_literals_match_the_struct_codecs():
    # transcode_runtime_table spells these widths as int literals.
    assert (wire._HEADER.size, wire._FUNCTION.size, wire._RECORD.size, wire._LOCATION.size) == (
        24, 32, 32, 16,
    )
    assert (
        wire.RUNTIME_HEADER_SIZE, wire.RUNTIME_FUNCTION_SIZE, wire.RUNTIME_RECORD_SIZE,
        wire.RUNTIME_LIVE_SET_SIZE, wire.RUNTIME_LOCATION_SIZE, wire.RUNTIME_RARE_SIZE,
    ) == (40, 32, 8, 8, 4, 16)


def _location_row(offset, owned=False, register=29, **changes):
    row = {
        "kind": LOCATION_STACK_INDIRECT,
        "flags": LOCATION_MANAGED | (LOCATION_OWNED if owned else 0),
        "size": 8, "register": register, "base": -1, "offset": offset, "extent": 8,
    }
    row.update(changes)
    return (row["kind"], row["flags"], row["size"], row["register"], row["base"],
            row["offset"], row["extent"])


def _raw_table(functions, table, arch=ARCH_AARCH64, function_count=None, table_count=None):
    """A version 2 payload from raw rows.

    A function is (id, address, code size, frame size, records); a record is
    (safepoint id, pc, exceptional offset, continuation id, location count,
    kind, flags, location index); a table row is _location_row's fields.
    """
    rows = [struct.pack(
        "<8sHBBIII", wire.MAGIC, 2, arch, 8,
        len(functions) if function_count is None else function_count,
        len(table) if table_count is None else table_count, 0,
    )]
    for function_id, address, code_size, frame_size, records in functions:
        rows.append(struct.pack("<QQIIII", function_id, address, code_size, frame_size, len(records), 0))
        for safepoint_id, pc, exceptional, continuation, count, kind, flags, index in records:
            rows.append(struct.pack(
                "<QIIIHHBBHI", safepoint_id, pc, exceptional, continuation, count, 0,
                kind, flags, 0, index,
            ))
    rows.extend(struct.pack("<BBHHhiI", *row) for row in table)
    return b"".join(rows)


def _raw_offsets(functions):
    return tuple((function[0], 24 + 8 + 32 * position + 32 * sum(len(f[4]) for f in functions[:position]))
                 for position, function in enumerate(functions))


def _random_functions(rng, table_count):
    kinds = (SAFEPOINT_ENTRY, SAFEPOINT_LOOP, SAFEPOINT_CALL, SAFEPOINT_EXCEPTION, SAFEPOINT_CONTINUATION)
    functions = []
    safepoint_id = 1
    for position in range(rng.randrange(1, 9)):
        records = []
        for record in range(rng.randrange(0, 40)):
            # Overlapping windows, repeated windows and empty sets all occur.
            index = rng.randrange(0, table_count + 1)
            count = rng.randrange(0, min(6, table_count - index) + 1)
            kind = rng.choice(kinds)
            flags = rng.choice((0, 0, 0, RECORD_HAS_EXCEPTION_EDGE, RECORD_SUSPENDED))
            exceptional = rng.choice((NO_OFFSET, NO_OFFSET, rng.randrange(0, 4096)))
            continuation = rng.choice((0, 0, rng.randrange(1, 1 << 32)))
            records.append((safepoint_id, rng.randrange(0, 1 << 32), exceptional, continuation,
                            count, kind, flags, index))
            safepoint_id += 1
        function_id = rng.choice((position + 1, (1 << 64) - 1 - position, rng.randrange(1 << 64)))
        functions.append((function_id, rng.randrange(1 << 64), rng.randrange(1 << 32),
                          rng.randrange(1 << 32), records))
    return functions


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize("arch, register", [(ARCH_AARCH64, 29), (ARCH_X86_64, 6)])
def test_transcoder_matches_the_reference_walk(seed, arch, register):
    import random

    rng = random.Random(seed)
    table = [_location_row(-8 * rng.randrange(1, 4096), rng.random() < 0.5, register)
             for _ in range(rng.randrange(0, 24))]
    functions = _random_functions(rng, len(table))
    payload = _raw_table(functions, table, arch)
    offsets = _raw_offsets(functions)
    assert offsets == tuple(zip((f[0] for f in functions), function_address_offsets(payload)))
    requested = tuple(rng.sample(offsets, len(offsets)))
    expected = wire._transcode_runtime_table_reference(payload, requested)
    assert transcode_runtime_table(payload, requested) == expected


def _diagnostic(function, payload, offsets):
    try:
        function(payload, offsets)
    except Exception as exc:  # the reference's exact type and text
        return type(exc), str(exc)
    raise AssertionError("malformed table was accepted")


def _malformed_tables():
    good = _location_row(-16)
    call = SAFEPOINT_CALL
    one = [(1, 0, 64, 16, [(1, 4, NO_OFFSET, 0, 1, call, 0, 0)])]
    two = [(1, 0, 64, 16, [(1, 4, NO_OFFSET, 0, 1, call, 0, 0), (2, 8, NO_OFFSET, 0, 1, call, 0, 1)])]
    yield "truncated function", _raw_table(one, [good])[:30], one
    yield "truncated record", _raw_table(one, [good], table_count=0)[:60], one
    yield "records overrun the table", _raw_table(one, [good], table_count=0), one
    yield "trailing byte", _raw_table(one, [good]) + b"\0", one
    yield "missing function", _raw_table(one, [good], function_count=2), one
    yield "huge function count", _raw_table(one, [good], function_count=(1 << 32) - 1), one
    yield "huge table count", _raw_table(one, [good], table_count=(1 << 32) - 1), one
    yield "set past the table", _raw_table(
        [(1, 0, 64, 16, [(1, 4, NO_OFFSET, 0, 2, call, 0, 0)])], [good]), one
    for name, row in (
        ("positive offset", _location_row(16)),
        ("zero offset", _location_row(0)),
        ("unaligned offset", _location_row(-12)),
        ("register", _location_row(-16, register=30)),
        ("base", _location_row(-16, base=3)),
        ("size", _location_row(-16, size=4)),
        ("extent", _location_row(-16, extent=16)),
        ("kind", _location_row(-16, kind=LOCATION_STACK_INDIRECT + 1)),
        ("unmanaged", _location_row(-16, flags=LOCATION_OWNED)),
    ):
        yield name, _raw_table(two, [row, _location_row(-24)]), two
    # Both orders of a bad location and a set past the table.
    yield "bad slot then overrun", _raw_table(
        [(1, 0, 64, 16, [(1, 4, NO_OFFSET, 0, 1, call, 0, 0), (2, 8, NO_OFFSET, 0, 3, call, 0, 0)])],
        [_location_row(16), good]), two
    yield "overrun then bad slot", _raw_table(
        [(1, 0, 64, 16, [(1, 4, NO_OFFSET, 0, 3, call, 0, 0), (2, 8, NO_OFFSET, 0, 1, call, 0, 0)])],
        [_location_row(16), good]), two


@pytest.mark.parametrize("name, payload, functions", list(_malformed_tables()),
                         ids=[case[0] for case in _malformed_tables()])
def test_transcoder_reports_the_reference_walks_first_error(name, payload, functions):
    offsets = ((functions[0][0], 32),)
    expected = _diagnostic(wire._transcode_runtime_table_reference, payload, offsets)
    assert _diagnostic(transcode_runtime_table, payload, offsets) == expected


def _valid_functions(rng, table, final_addresses):
    """Semantically valid raw functions whose sets reference ``table``."""
    functions = []
    safepoint_id = 1
    function_id = 0
    for _position in range(rng.randrange(1, 7)):
        function_id += rng.randrange(1, 1 << 20)
        code_size = rng.randrange(64, 1 << 16)
        pcs = sorted(rng.sample(range(1, code_size), rng.randrange(0, min(30, code_size - 1))))
        records = []
        deepest = 0
        for pc in pcs:
            index = rng.randrange(0, len(table) + 1)
            count = rng.randrange(0, min(5, len(table) - index) + 1)
            for row in table[index:index + count]:
                deepest = max(deepest, -row[5])
            kind = rng.choice((SAFEPOINT_ENTRY, SAFEPOINT_LOOP, SAFEPOINT_CALL,
                               SAFEPOINT_EXCEPTION, SAFEPOINT_CONTINUATION))
            flags, exceptional, continuation = 0, NO_OFFSET, 0
            if kind == SAFEPOINT_EXCEPTION:
                flags, exceptional = RECORD_HAS_EXCEPTION_EDGE, rng.randrange(0, code_size)
            elif kind == SAFEPOINT_CONTINUATION:
                flags, continuation = RECORD_SUSPENDED, rng.randrange(1, 1 << 32)
            records.append((safepoint_id, pc, exceptional, continuation, count, kind, flags, index))
            safepoint_id += 1
        frame_size = (deepest + 15) // 16 * 16 + 16 * rng.randrange(0, 3)
        address = rng.randrange(1, 1 << 48) if final_addresses else 0
        functions.append((function_id, address, code_size, frame_size, records))
    return functions


def _validation(function, payload):
    try:
        function(payload)
    except Exception as exc:  # the walk's exact type and text
        return type(exc), str(exc)
    return None


@pytest.mark.parametrize("final_image", [False, True])
@pytest.mark.parametrize("seed", range(6))
def test_runtime_row_checks_match_the_materializing_walk(seed, final_image):
    import random

    rng = random.Random(1000 + seed)
    table = [_location_row(-8 * rng.randrange(1, 64), rng.random() < 0.5)
             for _ in range(rng.randrange(1, 16))]
    functions = _valid_functions(rng, table, final_addresses=final_image)
    runtime, _remapped = transcode_runtime_table(_raw_table(functions, table), _raw_offsets(functions))

    def checked(payload):
        return validate_runtime_table(payload, expected_arch=ARCH_AARCH64, final_image=final_image)

    def walked(payload):
        return wire._walk_runtime_table(payload, ARCH_AARCH64, final_image, True)

    assert _validation(checked, runtime) is None
    assert _validation(walked, runtime) is None
    # Corrupt one byte of a row (the header and size checks are shared), or
    # one row field, and require the walk's first error.
    rows = len(runtime) - wire.RUNTIME_HEADER_SIZE
    for _mutation in range(300):
        corrupt = bytearray(runtime)
        if rows and rng.random() < 0.7:
            position = wire.RUNTIME_HEADER_SIZE + rng.randrange(rows)
            corrupt[position] ^= rng.randrange(1, 256)
        elif rows >= 4:
            position = wire.RUNTIME_HEADER_SIZE + 4 * rng.randrange(rows // 4)
            corrupt[position:position + 4] = struct.pack(
                "<i", rng.choice((0, 1, -1, -8, 8, 2, 4, 16, -(1 << 31), (1 << 31) - 1)))
        else:
            continue
        payload = bytes(corrupt)
        assert _validation(checked, payload) == _validation(walked, payload)
