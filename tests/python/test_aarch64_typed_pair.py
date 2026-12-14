"""Exact scalar provenance pairing and noninstruction boundary cases."""
import pytest

from pcc.backend import self_backend_aarch64_typed_pair as typed
from pcc.backend.self_backend_aarch64_semantics import (
    TOKEN_REGISTER, TOKEN_ADDRESS, TOKEN_IMMEDIATE, ADDRESS_OFFSET,
    REGISTER_SP, REGISTER_XZR,
)


class PairEvents:
    def __init__(self):
        self.events = []

    def add(self, opcode, operands=(), barrier=None, text=None):
        record = len(self.events)
        self.events.append((opcode, list(operands), barrier, text))
        return record

    def emit(self, opcode, operands):
        return self.add(opcode, operands)

    def opcode(self, record):
        return self.events[record][0]

    def operands(self, record):
        return list(self.events[record][1])

    def memory_pair_barrier(self, record):
        return self.events[record][2]

    def transfer(self, opcode, reg, base, offset):
        return self.add(opcode, [(TOKEN_REGISTER, reg, 0, 0),
            (TOKEN_ADDRESS, ADDRESS_OFFSET, 2, 0), (TOKEN_REGISTER, base, 0, 0),
            (TOKEN_IMMEDIATE, offset, 10, 1)])


def test_pair_output_retains_canonical_provenance():
    ctx = PairEvents()
    records = [ctx.transfer("stur", 9, 29, -16), ctx.transfer("str", 10, 29, -8)]
    out = typed.pair_adjacent_aarch64_64bit_memory_ops_records(ctx, records)
    assert len(out) == 1
    assert ctx.opcode(out[0]) == "stp"
    assert ctx.operands(out[0]) == [(TOKEN_REGISTER, 9, 0, 0), (TOKEN_REGISTER, 10, 0, 0),
        (TOKEN_ADDRESS, ADDRESS_OFFSET, 2, 0), (TOKEN_REGISTER, 29, 0, 0),
        (TOKEN_IMMEDIATE, -16, 10, 1)]


@pytest.mark.parametrize("offset,expected", [(-520, 2), (-512, 1), (0, 1), (504, 1), (512, 2), (3, 2)])
def test_pair_signed_scaled_range(offset, expected):
    ctx = PairEvents()
    records = [ctx.transfer("ldr", 9, REGISTER_SP, offset), ctx.transfer("ldur", 10, REGISTER_SP, offset + 8)]
    assert len(typed.pair_adjacent_aarch64_64bit_memory_ops_records(ctx, records)) == expected


@pytest.mark.parametrize("first,second,base", [(9, 9, 29), (29, 9, 29), (9, 29, 29)])
def test_load_pair_rejects_overlap(first, second, base):
    ctx = PairEvents()
    records = [ctx.transfer("ldr", first, base, 0), ctx.transfer("ldr", second, base, 8)]
    assert typed.pair_adjacent_aarch64_64bit_memory_ops_records(ctx, records) == records


@pytest.mark.parametrize("reg,expected", [(REGISTER_XZR, 1), (9, 2)])
def test_descending_stores_only_reverse_zero(reg, expected):
    ctx = PairEvents()
    records = [ctx.transfer("stur", reg, 29, -8), ctx.transfer("stur", reg, 29, -16)]
    assert len(typed.pair_adjacent_aarch64_64bit_memory_ops_records(ctx, records)) == expected


@pytest.mark.parametrize("enabled", [True, False])
def test_nested_barriers_are_removed_without_pairing_protected_records(enabled):
    ctx = PairEvents()
    first = ctx.transfer("str", 9, REGISTER_SP, 0)
    second = ctx.transfer("str", 10, REGISTER_SP, 8)
    begin = ctx.add("", barrier=True)
    end = ctx.add("", barrier=False)
    assert typed.pair_adjacent_aarch64_64bit_memory_ops_records(ctx, [begin, begin, first, second, end, end], enabled=enabled) == [first, second]


@pytest.mark.parametrize("opening", ["ldxr", "ldaxr", "ldxp", "ldaxp"])
@pytest.mark.parametrize("closing", ["stxr", "stlxr", "stxp", "stlxp", "clrex"])
def test_exclusive_monitor_intervals(opening, closing):
    ctx = PairEvents()
    first = ctx.transfer("str", 9, REGISTER_SP, 0)
    second = ctx.transfer("str", 10, REGISTER_SP, 8)
    start = ctx.add(opening)
    stop = ctx.add(closing)
    out = typed.pair_adjacent_aarch64_64bit_memory_ops_records(ctx, [start, first, second, stop, first, second])
    assert out[:4] == [start, first, second, stop]
    assert len(out) == 5


@pytest.mark.parametrize("begin", [True, False])
def test_unbalanced_barrier_fails_closed(begin):
    ctx = PairEvents()
    with pytest.raises(Exception, match="barrier"):
        typed.pair_adjacent_aarch64_64bit_memory_ops_records(ctx, [ctx.add("", barrier=begin)])


def test_nontransfer_events_do_not_probe_pair_operands():
    class CountingEvents(PairEvents):
        def __init__(self):
            super().__init__()
            self.reads = []

        def opcode(self, record):
            self.reads.append(record)
            return super().opcode(record)

    ctx = CountingEvents()
    records = [ctx.add("mov"), ctx.add("ret"), ctx.add("nop")]
    assert typed.pair_adjacent_aarch64_64bit_memory_ops_records(ctx, records) == records
    assert ctx.reads == records


_SPARSE_ALPHABET = ("ldr", "str", "ldur", "stur", "ldaxr", "stlxr", "clrex", "nop", "begin", "end")


def _sparse_model(seq):
    from pcc.backend.self_backend_aarch64_semantics import semantic_opcode_id
    ctx = PairEvents()
    records = []
    positions_kind = []
    for i, name in enumerate(seq):
        if name in ("begin", "end"):
            records.append(ctx.add("", barrier=(name == "begin")))
            positions_kind.append(-1)
            continue
        if name in ("ldr", "str", "ldur", "stur"):
            # Adjacent words so neighbours can pair; distinct registers.
            records.append(ctx.transfer(name, 9 + i, 29, 8 * i))
        else:
            records.append(ctx.add(name, [(TOKEN_REGISTER, 9 + i, 0, 0)]))
        positions_kind.append(typed._PAIR_OPCODE_KIND[semantic_opcode_id(name)])
    return ctx, records, positions_kind


def _run_pair(route, seq, enabled):
    ctx, records, kinds = _sparse_model(seq)
    wanted = typed._PAIR_KIND_BEGIN | typed._PAIR_KIND_END | (typed._PAIR_KIND_MEMORY if enabled else 0)
    positions = [i for i, kind in enumerate(kinds) if kind == -1 or kind & wanted]
    try:
        if route == "dense":
            out = typed.pair_adjacent_aarch64_64bit_memory_ops_records(ctx, records, enabled=enabled)
        else:
            out = typed._sparse_pair_records(ctx, records, positions, enabled)
    except typed.BackendUnavailable as error:
        return ("error", str(error))
    return [(ctx.opcode(r), ctx.operands(r), ctx.memory_pair_barrier(r)) for r in out]


@pytest.mark.parametrize("count", (4, 16, 64))
def test_sparse_isolated_transfers_do_not_decode_operands(count):
    ctx = PairEvents()
    records = []
    positions = []
    for _ in range(count):
        positions.append(len(records))
        records.extend([ctx.transfer("ldr", 9, 29, 0), ctx.add("nop")])
    reads = []
    original = ctx.operands

    def observe(record):
        reads.append(record)
        return original(record)

    ctx.operands = observe
    assert typed._sparse_pair_records(ctx, records, positions) == records
    assert not reads
    positions.extend([len(records), len(records) + 1])
    records.extend([ctx.transfer("ldr", 9, 29, 0), ctx.transfer("ldr", 10, 29, 8)])
    paired = typed._sparse_pair_records(ctx, records, positions)
    assert paired[:-1] == records[:-2] and ctx.opcode(paired[-1]) == "ldp"
    assert reads == records[-2:]


@pytest.mark.parametrize("enabled", (True, False))
@pytest.mark.parametrize("width", (1, 2, 3, 4))
def test_sparse_pair_matches_dense_loop(enabled, width):
    # Only barriers, exclusive markers and pairable transfers are visited;
    # every other record is copied in a run with the state unchanged.
    from itertools import product
    for seq in product(_SPARSE_ALPHABET, repeat=width):
        assert _run_pair("sparse", seq, enabled) == _run_pair("dense", seq, enabled), seq


class _NativePairLanes:
    """Record lane 1 (family) and header lane 0 (opcode ID) only."""

    def __init__(self, families, opcodes):
        self.buffers = {
            100: [x for family in families for x in (0, family, 0, 0)],
            200: [x for opcode in opcodes for x in (opcode, 1, 0, 0)],
        }
        self.loads = []

    def load(self, base, offset):
        assert base in (100, 200) and offset % 8 == 0
        assert 0 <= offset // 8 < len(self.buffers[base])
        assert offset % 32 == (8 if base == 100 else 0)
        self.loads.append((base, offset))
        return self.buffers[base][offset // 8]

    def bind(self, monkeypatch):
        monkeypatch.setattr(typed, "load_i64", self.load)


def test_native_pair_positions_read_family_then_opcode(monkeypatch):
    from pcc.backend.self_backend_aarch64_fragments import (
        EMISSION_RECORD_EMPTY, EMISSION_RECORD_LABEL, EMISSION_RECORD_MEMORY_PAIR_BARRIER,
    )
    from pcc.backend.self_backend_aarch64_semantics import semantic_opcode_id as op
    names = ["ldr", "nop", "barrier", "label", "stlxr", "empty", "add", "ldaxr", "stur", "clrex"]
    families = [EMISSION_RECORD_MEMORY_PAIR_BARRIER if n == "barrier" else EMISSION_RECORD_LABEL
                if n == "label" else EMISSION_RECORD_EMPTY if n == "empty" else 0 for n in names]
    opcodes = [0 if f < 0 else op(n) for n, f in zip(names, families)]
    model = _NativePairLanes(families, opcodes)
    model.bind(monkeypatch)
    records = [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]
    assert typed._native_pair_positions(100, 200, len(names), records, True) == [0, 1, 2, 5, 7, 9]
    # Events never read a header; instructions read family then opcode.
    assert model.loads[:3] == [(100, 9 * 32 + 8), (200, 9 * 32), (100, 8 * 32 + 8)]
    assert not {(200, r * 32) for r in (2, 3, 5)} & set(model.loads)
    assert typed._native_pair_positions(100, 200, len(names), records, False) == [0, 2, 5, 7]


@pytest.mark.parametrize("kind", ("past_end", "negative", "zero_opcode", "unknown_opcode"))
def test_native_pair_positions_deny_to_dense_loop(monkeypatch, kind):
    from pcc.backend.self_backend_aarch64_semantics import semantic_opcode_id as op
    opcodes = [op("ldr"), op("str")]
    records = [0, 1]
    if kind == "past_end":
        records.append(2)
    elif kind == "negative":
        records.append(-1)
    elif kind == "zero_opcode":
        opcodes[1] = 0
    else:
        opcodes[1] = len(typed._PAIR_OPCODE_KIND)
    model = _NativePairLanes([0, 0], opcodes)
    model.bind(monkeypatch)
    assert typed._native_pair_positions(100, 200, 2, records, True) is None
