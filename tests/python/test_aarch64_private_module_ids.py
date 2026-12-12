from pcc.backend import self_backend_aarch64_darwin as arm
from pcc.backend import self_backend_aarch64_darwin_mem as mem
from pcc.backend import self_backend_aarch64_host_flat_sequence as flat
from pcc.backend import self_backend_aarch64_typed_peepholes as pee
from pcc.backend.self_backend_value_arena import CompilerIntArena
from pcc.backend.native_object import encode_native_object_from_sections


def build(private):
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink=None
    try:
        sink=arm._NativeAArch64Emission(optimize=True,owned_stack_windows=True)
        f=sink.fragments
        sink._owns_window_mask=True
        sink._span_owner_transfer=pee._SpanOwnerTransfer(f.spans)
        sink._span_owner_transfer.flat_sequence=True
        sink._peephole_boundary_retirement=pee._PeepholeBoundaryRetirement(f)
        assert flat.initialize_private_packed_lanes(f)
        if private:
            assert flat.begin_private_module_ids(sink)
        sink.append_code_directive(arm.EMISSION_DIRECTIVE_TEXT_SECTION)
        for i in range(2):
            done='L_done'+str(i)
            sink.append_label('_f'+str(i))
            a=mem.emitted_branch_line('b',done)
            b=mem.emitted_move_register_line('x0','x1')
            part=f.new_fragment()
            f.append_memory(part,'str','x2','x29',0)
            # Delay publication of one constructed fragment.  Physical IDs
            # differ from logical order; the private collector must preserve it.
            sink.append(a)
            sink.publish_fragment(part)
            sink.append(b)
            sink.append_label(done)
            sink.append(mem.emitted_direct_call_line('_callee'))
            sink.append(mem.emitted_fixed_instruction_line('ret'))
            sink.release_captured_function()
        if private:
            assert f.spans.length(sink.module_span)==0
            flat.commit_private_module_ids(sink)
        ids=CompilerIntArena()
        try:
            f.copy_record_ids(sink.module_span,ids)
            order=tuple(ids._values)
        finally:
            ids.close()
        assert order!=tuple(range(len(order)))
        f.semantics.require_complete(f.records,len(f.symbol_names))
        before=(order,list(f.symbol_names),tuple(f.records._values),
                tuple(f.semantics.headers._values),tuple(f.semantics.tokens._values))
        sink.finish_optimized_instructions(set(),[])
        sections,undefined=sink.builder.finish()
        return before,encode_native_object_from_sections(sections,undefined=undefined)
    finally:
        if sink is not None:
            sink.close()
        mem.end_direct_instruction_capture()


def test_private_module_ids_interleaved_delayed_fragment():
    assert build(False)==build(True)


from contextlib import contextmanager
import pytest
from pcc.backend import BackendUnavailable


@contextmanager
def private_scope():
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink=arm._NativeAArch64Emission(optimize=True,owned_stack_windows=True)
    try:
        f=sink.fragments
        sink._owns_window_mask=True
        sink._span_owner_transfer=pee._SpanOwnerTransfer(f.spans)
        sink._span_owner_transfer.flat_sequence=True
        assert flat.initialize_private_packed_lanes(f)
        assert flat.begin_private_module_ids(sink)
        yield sink
    finally:
        sink.close()
        assert sink.fragments._private_module_ids is None
        mem.end_direct_instruction_capture()


def test_private_ids_no_commit_on_failed_direct_append(monkeypatch):
    from pcc.backend.arm64_encode import EncodeError
    with private_scope() as sink:
        f=sink.fragments
        sink.append_label("L_first")
        line=mem.emitted_branch_line("b","L_done")
        sink.direct_records._values[2]=7
        before=(tuple(f.records._values),tuple(f.semantics.headers._values),
                tuple(f.semantics.tokens._values),tuple(f._private_module_ids))
        with pytest.raises(EncodeError):
            sink.append(line)
        after=(tuple(f.records._values),tuple(f.semantics.headers._values),
               tuple(f.semantics.tokens._values),tuple(f._private_module_ids))
        assert before==after
        assert sink.direct_index==0


def test_private_ids_reject_reset_and_foreign_span():
    with private_scope() as sink:
        f=sink.fragments
        sink.append_label("L_first")
        with pytest.raises(RuntimeError,match="private module capture"):
            f.reset()
        f.spans.append(sink.module_span,0)
        with pytest.raises(BackendUnavailable,match="owner changed"):
            flat.commit_private_module_ids(sink)


def test_private_ids_fragment_invalid_does_not_publish():
    with private_scope() as sink:
        f=sink.fragments
        sink.append_label("L_first")
        part=f.new_fragment()
        f.append_memory(part,"str","x2","x29",0)
        f.spans.append(part,9999)
        before=list(f._private_module_ids)
        with pytest.raises(BackendUnavailable,match="record ID is invalid"):
            sink.publish_fragment(part)
        assert f._private_module_ids==before


def test_private_ids_public_denied():
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink=arm._NativeAArch64Emission(optimize=True,owned_stack_windows=True)
    try:
        assert flat.initialize_private_packed_lanes(sink.fragments)
        assert not flat.begin_private_module_ids(sink)
    finally:
        sink.close()
        mem.end_direct_instruction_capture()


def test_private_ids_reject_pending_producer():
    with private_scope() as sink:
        mem.emitted_move_register_line("x0","x1")
        with pytest.raises(BackendUnavailable,match="pending direct records"):
            flat.commit_private_module_ids(sink)


def test_private_ids_reject_replaced_bulk_commit(monkeypatch):
    with private_scope() as sink:
        f=sink.fragments
        sink.append_label("L_first")
        monkeypatch.setattr(type(f.spans),"append_id_list",lambda *args: None)
        with pytest.raises(BackendUnavailable,match="owner changed"):
            flat.commit_private_module_ids(sink)
        assert f._private_module_ids==[0]
