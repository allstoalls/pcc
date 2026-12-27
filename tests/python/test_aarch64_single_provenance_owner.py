"""One producer record owner, exact selected event order, no host-only route."""
import pytest
import sys

from pcc.backend import BackendUnavailable
from pcc.backend import self_backend_aarch64_darwin as emitter
from pcc.backend import self_backend_aarch64_darwin_mem as mem
from pcc.backend import self_backend_aarch64_semantics as sem
from pcc.backend import self_backend_aarch64_fragments as frag
from pcc.backend.self_backend_value_arena import CompilerIntArena
from pcc.backend.self_backend_aarch64_typed_pass_context import TypedPassContext
from pcc.backend.native_object import encode_native_object_from_sections


def _snapshot(sink):
    f = sink.fragments
    owner = f.semantics
    ctx = TypedPassContext(f, owner)
    ids = ctx.read_span(sink.module_span)
    rows = []
    for record_id in ids:
        r = ctx.record(record_id)
        first = r.first
        fourth = r.fourth
        if r.second == frag.EMISSION_RECORD_LABEL:
            first = f.symbol_names[first]
        if fourth >= 0:
            fourth = f.symbol_names[fourth]
        tokens = []
        for kind, value, a, b in ctx.operands(record_id):
            if kind == sem.TOKEN_SYMBOL:
                value = f.symbol_names[value]
            tokens.append((kind, value, a, b))
        rows.append((first, r.second, r.third, fourth, ctx.opcode(record_id), tokens))
    return ids, rows


def _capture(shared, packed, *, ranges=False, repetitions=0):
    from pcc.backend import self_backend_aarch64_host_flat_sequence as flat
    from pcc.backend.self_backend_aarch64_typed_peepholes import _SpanOwnerTransfer
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink = None
    try:
        sink = emitter._NativeAArch64Emission(optimize=True, owned_stack_windows=packed)
        if packed:
            sink._owns_window_mask = True
            sink._span_owner_transfer = _SpanOwnerTransfer(sink.fragments.spans)
            sink._span_owner_transfer.flat_sequence = True
            assert flat.initialize_private_packed_lanes(sink.fragments)
            assert flat.begin_private_module_ids(sink)
        if shared:
            sink._bind_shared_direct_capture()
        sink._capture_ranges = ranges
        sink._defer_module_span = ranges and not packed
        sink.append_code_directive(frag.EMISSION_DIRECTIVE_TEXT_SECTION)
        sink.append_code_directive(frag.EMISSION_DIRECTIVE_GLOBAL, symbol="_f")
        sink.append_label("_f")
        # All direct parts are selected before the return-address label is
        # published. Record IDs must be allowed out of append order.
        parts = [
            mem.emitted_move_register_line("x0", "x1"),
            mem.emitted_direct_call_line("callee"),
            mem.emitted_memory_instruction_line("stur", "x0", "x29", -8),
            mem.emitted_memory_instruction_line("stur", "x1", "x29", -16),
            mem.emitted_branch_line("b", "L_exit"),
        ]
        pending_count = len(sink.direct_records)
        if shared:
            assert pending_count == len(parts)
            assert len(sink.direct_semantics.headers) == len(sink.direct_semantics.tokens) == 0
            assert len(sink.direct_symbols) == 0
        else:
            assert pending_count == len(parts) * 4
        if ranges:
            sink._capture_range(parts, 0, 2)
        else:
            sink.extend(parts[:2])
        sink.append_label("L_pcc_smap_1")
        sink.append_empty()
        if ranges:
            sink._capture_range(parts, 2, len(parts))
        else:
            sink.extend(parts[2:])
        sink.append_label("L_exit")
        for _ in range(repetitions):
            part = sink.fragments.new_fragment()
            sink.fragments.append_nop(part)
            sink.publish_fragment(part)
            sink.extend([mem.emitted_move_register_line("x0", "x1")])
        # Indirect marker, then an interleaved label and local instruction.
        indirect = mem.emitted_indirect_branch_line("blr", "x10")
        result = mem.emitted_move_register_line("x0", "x2")
        sink.append(indirect)
        sink.append_label("L_pcc_smap_2")
        sink.append(result)
        sink.append(mem.emitted_fixed_instruction_line("ret"))
        sink.append_label("L_f_end")
        record_count = len(sink.fragments.records)
        token_count = len(sink.fragments.semantics.tokens)
        sink.release_captured_function()
        assert len(sink.direct_records) == 0
        assert len(sink.fragments.records) == record_count
        assert len(sink.fragments.semantics.tokens) == token_count
        # A later function reuses the empty pending queue without clearing
        # the live module's records, provenance or symbol identity space.
        sink.append_label("_g")
        sink.append(mem.emitted_page_line("x9", "_global"))
        sink.append(mem.emitted_fixed_instruction_line("ret"))
        sink.append_label("L_g_end")
        sink.release_captured_function()
        if packed:
            flat.commit_private_module_ids(sink)
        elif ranges:
            spans = sink.fragments.spans
            assert spans.length(sink.module_span) == 0
            size = len(sink.scratch)
            sink._commit_module_span()
            bounds = spans.single_run_bounds(sink.module_span)
            assert bounds.first >= 0 and bounds.second - bounds.first == size
            assert not spans.is_checked_run(sink.module_span)
            assert len(sink.scratch) == 0
        order, rows = _snapshot(sink)
        if shared:
            assert order != sorted(order)
        # Each unique immutable physical record is still represented. The
        # selected module owner may now intern identical instruction records;
        # canonical event occurrences are compared in the differential below.
        assert set(order) == set(range(len(sink.fragments.records) // 4))
        if not shared:
            assert len(order) == len(set(order))
        sink.finish_optimized_instructions({"L_pcc_smap_1", "L_pcc_smap_2"}, [])
        sink.builder.finalize_text_layout()
        sections, undefined = sink.builder.finish()
        offsets = sink.builder.text_label_offsets()
        obj = encode_native_object_from_sections(sections, undefined=undefined)
        assert sink.fallback_lines == []
        return rows, obj, offsets
    finally:
        if sink is not None:
            sink.close()
        mem.end_direct_instruction_capture()


@pytest.mark.parametrize("packed", (False, True))
def test_shared_capture_interleaves_exact_events_and_native_object(packed):
    assert _capture(False, packed) == _capture(True, packed)


@pytest.mark.parametrize("repetitions", (4, 16, 64))
@pytest.mark.parametrize("packed", (False, True))
def test_private_ranges_preserve_order_and_final_bytes(repetitions, packed):
    expected = _capture(True, packed, repetitions=repetitions)
    assert _capture(True, packed, ranges=True, repetitions=repetitions) == expected


@pytest.fixture
def selected_run(monkeypatch):
    """Drive the single-run reader over host lanes, with no raw memory access."""
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink = emitter._NativeAArch64Emission(optimize=True)
    try:
        sink._bind_shared_direct_capture()
        sink._capture_ranges = sink._owns_window_mask = True
        sink.collecting_optimized = False
        sink.builder.begin_text_section()
        f = sink.fragments
        checked = []
        validate = emitter.validate_emitted_label_name

        def check(symbol):
            checked.append(symbol)
            validate(symbol)

        def publish(rows, capacity):
            for row in rows:
                f.records.append4(*row)
            f.spans.append_id_list(sink.module_span, list(range(len(rows))))
            # CPython normally has no allocated native capacity or address.
            with monkeypatch.context() as patch:
                lanes = f.records._values
                patch.setattr(sink.scratch, "_capacity", capacity)
                patch.setattr(f.records, "_address", id(lanes))
                patch.setattr(emitter, "int_to_ptr", lambda key: {id(lanes): lanes}[key])
                patch.setattr(emitter, "load_i64", lambda storage, offset: storage[offset // 8])
                patch.setattr(emitter, "validate_emitted_label_name", check)
                sink.publish_fragment(sink.module_span)

        yield sink, checked, publish
    finally:
        sink.close()
        mem.end_direct_instruction_capture()


@pytest.mark.parametrize("capacity", [0, 1, 2, 128])
def test_selected_run_reuses_only_scratch_that_already_fits(selected_run, capacity):
    sink, checked, publish = selected_run
    sink.fragments.symbol_names.extend(["_second", "_first"])
    ids = (1, 0, 1, 0)
    publish([(0x94000000, emitter.EMITTED_INSTRUCTION_CALL, emitter.STRUCTURED_FIXUP_CALL, i)
             for i in ids], capacity)
    assert checked == ["_first", "_second"] + [
        sink.fragments.symbol_names[i] for i in ids[2:] if i >= capacity
    ]
    assert sink.symbol_names == ["_first", "_second"]
    assert sink.symbol_ids == {"_first": 0, "_second": 1}
    text = sink.builder.current.text_builder
    assert text.pc == 16 and sink.structured_count == sink.direct_count == sink.call_count == 4
    assert len(sink.scratch) == 0
    assert text.structured_relocations._values == [
        field for i in range(4) for field in (i, emitter.STRUCTURED_FIXUP_CALL, i % 2)
    ]


@pytest.mark.parametrize("reason", ["observer", "pending", "occupied"])
def test_single_run_alone_does_not_authorize_symbol_reuse(selected_run, reason):
    sink, checked, publish = selected_run
    sink.fragments.symbol_names.append("_call")
    if reason == "observer":
        sink._owns_window_mask = False
    elif reason == "pending":
        sink._defer_module_span = True
    else:
        sink.scratch.append(12)
    publish([(0x94000000, emitter.EMITTED_INSTRUCTION_CALL, emitter.STRUCTURED_FIXUP_CALL, 0)] * 2, 8)
    assert checked == ["_call", "_call"]
    assert sink.scratch._values == ([12] if reason == "occupied" else [])


@pytest.mark.parametrize("case", ["patched", "dotted", "bad_family", "unknown_kind", "range"])
def test_selected_run_rechecks_each_use_of_a_symbol(selected_run, case):
    sink, checked, publish = selected_run
    call = (0x94000000, emitter.EMITTED_INSTRUCTION_CALL, emitter.STRUCTURED_FIXUP_CALL, 0)
    page = (0x90000000, emitter.EMITTED_INSTRUCTION_SCALAR, emitter.STRUCTURED_RELOCATION_PAGE21, 0)
    first = page if case == "dotted" else call
    sink.fragments.symbol_names.append(".data" if case == "dotted" else "_call")
    invalid, error, message = {
        "patched": ((call[0] + 1, *call[1:]), emitter.EncodeError, "unpatched"),
        "dotted": (call, emitter.EncodeError, "invalid emitted label"),
        "bad_family": ((call[0], page[1], *call[2:]), BackendUnavailable, "call family"),
        "unknown_kind": ((call[0], call[1], 8, 0), BackendUnavailable, "unsupported"),
        "range": ((*call[:3], 1), BackendUnavailable, "symbol ID"),
    }[case]
    with pytest.raises(error, match=message):
        publish([first, invalid], 8)
    assert sink.builder.current.text_builder.pc == 4
    assert sink.fragment_record_count == sink.direct_count == 1
    assert checked == (["data", ".data"] if case == "dotted" else ["_call"])


def test_private_selection_rejects_wrong_marker_pending_commit_and_partial_event(monkeypatch):
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink = emitter._NativeAArch64Emission(optimize=True)
    try:
        sink._bind_shared_direct_capture()
        sink._defer_module_span = sink._capture_ranges = True
        call = mem.emitted_direct_call_line("callee")
        with pytest.raises(BackendUnavailable, match="does not match"):
            sink.extend([sink._direct_placeholder])
        with pytest.raises(BackendUnavailable, match="pending records"):
            sink._commit_module_span()
        assert sink.direct_index == len(sink.scratch) == 0
        sink.extend([call])
        sink.release_captured_function()
        f = sink.fragments
        size = len(f.records)
        original = CompilerIntArena.append

        def fail(arena, value):
            original(arena, value)
            if arena is sink.scratch:
                raise MemoryError("selection interrupted")

        with monkeypatch.context() as patch:
            patch.setattr(CompilerIntArena, "append", fail)
            with pytest.raises(MemoryError, match="selection interrupted"):
                sink.append_empty()
        assert len(f.records) == len(f.semantics.headers) == size
        assert len(sink.scratch) == 1
        sink._commit_module_span()
        assert f.spans.length(sink.module_span) == 1
        f.spans.append(sink.module_span, 0)
        assert f.spans.single_run_bounds(sink.module_span).first == -1
        f.spans.reset()
        with pytest.raises(RuntimeError, match="stale"):
            f.spans.single_run_bounds(sink.module_span)
    finally:
        sink.close()
        mem.end_direct_instruction_capture()


@pytest.mark.parametrize("failure_lane", ("records", "pending"))
def test_shared_capture_rolls_back_all_lanes_before_pending_commit(monkeypatch, failure_lane):
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink = emitter._NativeAArch64Emission(optimize=True)
    try:
        sink._bind_shared_direct_capture()
        sink.append(mem.emitted_fixed_instruction_line("nop"))
        f = sink.fragments
        def lengths():
            return (len(f.records), len(f.semantics.headers), len(f.semantics.tokens), len(sink.direct_records))
        before = lengths()
        if failure_lane == "records":
            original = CompilerIntArena.append4
            def fail(self, *values):
                original(self, *values)
                if self is f.records:
                    raise MemoryError("record interrupted")
            monkeypatch.setattr(CompilerIntArena, "append4", fail)
        else:
            original = CompilerIntArena.append
            def fail(self, value):
                original(self, value)
                if self is sink.direct_records:
                    raise MemoryError("pending interrupted")
            monkeypatch.setattr(CompilerIntArena, "append", fail)
        with pytest.raises(MemoryError, match="interrupted"):
            mem.emitted_move_register_line("x0", "x1")
        assert lengths() == before
    finally:
        sink.close()
        mem.end_direct_instruction_capture()


def test_shared_pending_marker_mismatch_and_trailing_ids_reject():
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink = emitter._NativeAArch64Emission(optimize=True)
    try:
        sink._bind_shared_direct_capture()
        call = mem.emitted_direct_call_line("callee")
        with pytest.raises(BackendUnavailable, match="call marker"):
            sink.append(mem.DIRECT_INSTRUCTION_PLACEHOLDER)
        assert sink.direct_index == 0
        with pytest.raises(BackendUnavailable, match="trailing records"):
            sink.release_captured_function()
        sink.append(call)
        sink.release_captured_function()
        with pytest.raises(BackendUnavailable, match="truncated"):
            sink.append(call)
    finally:
        sink.close()
        mem.end_direct_instruction_capture()


def test_shared_owner_ends_without_double_closing_and_restores_normal_capture():
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink = emitter._NativeAArch64Emission(optimize=True)
    try:
        sink._bind_shared_direct_capture()
        with pytest.raises(BackendUnavailable, match="unavailable"):
            mem.bind_direct_module_capture(sink.fragments.records, sink.fragments.semantics,
                                           sink.fragments.symbol_names, sink.fragments.symbol_ids)
        sink.append(mem.emitted_fixed_instruction_line("nop"))
        sink.release_captured_function()
    finally:
        sink.close()
        mem.end_direct_instruction_capture()
    mem.begin_direct_instruction_capture(capture_semantics=True)
    try:
        mem.emitted_fixed_instruction_line("nop")
        assert len(mem.borrow_direct_instruction_records()) == 4
        assert len(mem.borrow_direct_instruction_semantics().headers) == 4
    finally:
        mem.end_direct_instruction_capture()


def test_actual_factory_matches_canonical_differential_object():
    from pcc.backend.self_backend_parse import parse_self_backend_module
    source = """
target triple = "arm64-apple-darwin"
declare i64 @callee(i64)
define i64 @f(i64 %x) {
entry:
  %call = call i64 @callee(i64 %x)
  %z = add i64 %call, 5
  %cond = icmp eq i64 %z, 42
  br i1 %cond, label %then, label %other
then:
  ret i64 %z
other:
  %v = add i64 %z, 1
  ret i64 %v
}
"""
    rows = []
    counts = []
    code = mem._capture_module_instruction.__code__
    for canonical in (False, True):
        count = [0]
        def observe(frame, event, arg):
            if event == "call" and frame.f_code is code:
                count[0] += 1
        previous = sys.getprofile()
        try:
            sys.setprofile(observe)
            transport = emitter.emit_aarch64_darwin_indexed_transport(
                parse_self_backend_module(source), optimize=True, structured_instructions=True,
                _canonical_differential=canonical,
            )
        finally:
            sys.setprofile(previous)
        sections, undefined = transport.assemble_sections()
        rows.append(encode_native_object_from_sections(sections, undefined=undefined))
        counts.append(count[0])
        if transport.encoded_line_records is not None:
            transport.encoded_line_records.close()
    assert counts[0] > 0 and counts[1] == 0
    assert rows[0] == rows[1]
