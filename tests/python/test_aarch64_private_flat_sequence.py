"""Private host single-sequence owner; public/native route contracts stay intact."""
from contextlib import contextmanager

import pytest

from pcc.backend import self_backend_aarch64_darwin as arm
from pcc.backend import self_backend_aarch64_darwin_mem as mem
from pcc.backend import self_backend_aarch64_host_flat_sequence as flat
from pcc.backend import self_backend_aarch64_typed_peepholes as pee
from pcc.backend import self_backend_aarch64_typed_pair as pair
from pcc.backend import self_backend_aarch64_typed_cfg as cfg
from pcc.backend.self_backend_aarch64_typed_pass_context import TypedPassContext
from pcc.backend.self_backend_aarch64_window_mask import NecessaryWindowMask
from pcc.backend.self_backend_value_arena import CompilerIntArena
from pcc.backend.self_backend_aarch64_semantics import semantic_opcode_id, semantic_immediate_token, semantic_immediate_value
from pcc.backend.self_backend_aarch64_fragments import AArch64EmissionFragments


@contextmanager
def sink_scope():
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink=arm._NativeAArch64Emission(optimize=True,owned_stack_windows=True)
    try:
        sink.append_code_directive(arm.EMISSION_DIRECTIVE_TEXT_SECTION)
        yield sink
    finally:
        sink.close()
        mem.end_direct_instruction_capture()


def fill(sink, *, rewrite=True):
    sink.append_label("_flat_test")
    f=sink.fragments;span=sink.module_span
    if rewrite:
        f.append_memory(span,"stur","x0","x29",-8)
        f.append_memory(span,"ldur","x1","x29",-8)
    else:
        f.append_move(span,"x0","x1")
    f.append_memory(span,"ldr","x2","x9",0)
    f.append_memory(span,"ldr","x3","x9",8)
    f.append_memory_pair_barrier(span,True)
    f.append_memory(span,"ldr","x4","x9",0)
    f.append_memory(span,"ldr","x5","x9",8)
    f.append_memory_pair_barrier(span,False)
    sink.append(mem.emitted_atomic_instruction_line("ldxrb","w12","x11"))
    f.append_memory(span,"ldr","x6","x9",0)
    f.append_memory(span,"ldr","x7","x9",8)
    sink.append(mem.emitted_atomic_instruction_line("stxrb","w13","x11","w12"))
    f.append_nop(span);sink.append("");sink.append_label("L_pcc_smap_first")
    sink.append(mem.emitted_direct_call_line("_callee"))
    f.append_nop(span);sink.append_label("L_pcc_smap_second")
    sink.append(mem.emitted_branch_line("b","L_done"))
    sink.append("");sink.append_label("L_done")
    f.append_move(span,"x0","x1")
    sink.append(mem.emitted_fixed_instruction_line("ret"))
    sink.release_captured_function()


def ids(owner,span):
    a=CompilerIntArena()
    try:
        owner.copy_ids(span,a)
        return list(a._values)
    finally:
        a.close()


def permit(sink):
    cap=pee._SpanOwnerTransfer(sink.fragments.spans)
    cap.flat_sequence=True
    return cap


def physical_state(sink):
    t=sink.builder.current.text_builder
    return (tuple(t.entries._values),tuple(t.structured_relocations._values),
            tuple(sink.symbol_names),sink.direct_count,sink.structured_count,
            sink.call_count,sink.move_count,sink.unscaled_count,sink.fragment_record_count,t.pc)


def test_single_flat_owner_alias_retire_and_stale_reference():
    with sink_scope() as sink:
        fill(sink);f=sink.fragments;old=f.spans;span=sink.module_span
        owner=flat.FlatSequenceOwner(f,f.semantics,span);a=owner.current
        before=ids(old,span);assert a.ids==before
        cache=owner.cache;cache.bind(owner,a,a.ids);codes=cache.sequence()
        b=owner.alias(a);assert b.ids is a.ids
        assert cache.bind(owner,b,b.ids) is a.ids and cache.sequence() is codes
        with pytest.raises(arm.EncodeError,match="stale flat"):owner._require(a)
        c=owner.retire(b);assert c.ids is b.ids and c.generation==b.generation+1
        assert cache.bind(owner,c,c.ids) is b.ids and cache.sequence() is codes
        with pytest.raises(arm.EncodeError,match="stale flat"):owner._require(b)
        assert ids(old,span)==before and not old.closed and f.spans.runs._length==0
        owner.close()


def test_invalid_commit_and_sealed_owner_reject():
    _assert_empty_atomic_initialization_and_wide_values()
    with sink_scope() as sink:
        fill(sink);f=sink.fragments;owner=flat.FlatSequenceOwner(f,f.semantics,sink.module_span);a=owner.current
        for wrong in ([-1],[10**9]):
            with pytest.raises(arm.EncodeError,match="record ID"):owner.publish(a,wrong,True)
            assert owner.current is a
        owner.seal_publication(a)
        with pytest.raises(arm.EncodeError,match="stale flat"):owner.alias(a)
        f.semantics.close()
        assert flat.flat_publication_ids(f,a) is a.ids
        f.spans.generation+=1
        with pytest.raises(arm.EncodeError,match="stale sealed"):flat.flat_publication_ids(f,a)
        owner.close()


def test_positive_private_stack_and_close_does_not_clear_old_owner():
    with sink_scope() as sink:
        fill(sink);f=sink.fragments;old=f.spans;span=sink.module_span;before=ids(old,span)
        cap=permit(sink);mask=NecessaryWindowMask()
        a=pee._run_owned_stack(f,f.semantics,span,1,cap,mask)
        assert type(a) is flat.FlatReference and not cap.valid and f.spans is not old
        assert ids(old,span)==before and a.owner.fragments is f
        b=pee._run_owned_stack(f,f.semantics,a,2,window_mask=mask)
        assert type(b) is flat.FlatReference and b.owner is a.owner
        assert f.spans.runs._length==0
        assert getattr(f,"_flat_sequence_owner") is a.owner
        f.close()
        assert a.owner.closed and getattr(f,"_flat_sequence_owner") is None


@pytest.mark.parametrize("reason",["public","debug","observer","no_change"])
def test_private_admission_denied_keeps_original_span(monkeypatch,reason):
    cases={"public":("nonempty","foreign"),"debug":("debug",),"observer":("observer",),"no_change":("allocate",)}
    for case in cases[reason]:
        with monkeypatch.context() as isolated:
            _assert_initial_rejection_preserves_all_backings(isolated,case)
    with sink_scope() as sink:
        fill(sink,rewrite=reason!="no_change");f=sink.fragments;span=sink.module_span
        cap=permit(sink);mask=NecessaryWindowMask()
        if reason=="public":cap.flat_sequence=False
        elif reason=="debug":f.semantics.verify_each=True
        elif reason=="observer":
            original=pee._Pass.finish
            monkeypatch.setattr(pee._Pass,"finish",lambda self:original(self))
        out=pee._run_owned_stack(f,f.semantics,span,1,cap,mask)
        assert type(out) is arm.CompilerInt2
        assert getattr(f,"_flat_sequence_owner",None) is None


def test_full_static_private_pipeline_matches_ordinary_module():
    _assert_full_packed_producer_and_canonical_no_change_parity(True)
    _assert_full_packed_producer_and_canonical_no_change_parity(False)
    states=[]
    for private in (False,True):
        with sink_scope() as sink:
            fill(sink);f=sink.fragments
            if private:
                sink._owns_window_mask=True
                sink._span_owner_transfer=permit(sink)
                sink._peephole_boundary_retirement=pee._PeepholeBoundaryRetirement(f)
            sink.finish_optimized_instructions(set(),[])
            assert f.closed and getattr(f,"_flat_sequence_owner",None) is None
            states.append(physical_state(sink))
    assert states[0]==states[1]


@pytest.mark.parametrize("enabled",[True,False])
def test_sparse_pair_and_extended_opcode_exact(enabled):
    outputs=[]
    for private in (False,True):
        with sink_scope() as sink:
            fill(sink);f=sink.fragments;s=f.semantics;span=sink.module_span
            ctx=TypedPassContext(f,s)
            if private:
                owner=flat.FlatSequenceOwner(f,s,span);ref=owner.current
                seq=owner.cache.bind(owner,ref,ref.ids)
                a=semantic_opcode_id("ldxrb");b=semantic_opcode_id("stxrb")
                assert a>=254 and b>=254 and a!=b
                pa=owner.cache.positions((a,));pb=owner.cache.positions((b,))
                assert len(pa)==len(pb)==1 and pa!=pb
                assert owner.cache.opcode_at(pa[0])==a and owner.cache.opcode_at(pb[0])==b
                records=flat.sparse_pair(ctx,seq,owner.cache,enabled=enabled)
                owner.close()
            else:
                records=pair.pair_adjacent_aarch64_64bit_memory_ops_records(ctx,ctx.read_span(span),enabled=enabled)
            outputs.append([(f.records.get4_unchecked(i).first,
                             f.records.get4_unchecked(i).second,
                             f.records.get4_unchecked(i).third,
                             f.records.get4_unchecked(i).fourth) for i in records])
    assert outputs[0]==outputs[1]


@pytest.mark.parametrize("begin",[True,False])
def test_sparse_pair_malformed_barrier_error_exact(begin):
    errors=[]
    for private in (False,True):
        with sink_scope() as sink:
            f=sink.fragments;span=sink.module_span;s=f.semantics
            f.append_memory_pair_barrier(span,begin);f.append_move(span,"x0","x1")
            ctx=TypedPassContext(f,s)
            with pytest.raises(arm.BackendUnavailable) as error:
                if private:
                    owner=flat.FlatSequenceOwner(f,s,span);a=owner.current
                    records=owner.cache.bind(owner,a,a.ids)
                    flat.sparse_pair(ctx,records,owner.cache)
                else:
                    pair.pair_adjacent_aarch64_64bit_memory_ops_records(ctx,ctx.read_span(span))
            errors.append(str(error.value))
    assert errors[0]==errors[1]


def lanes(f):
    return (f.records,f.semantics.headers,f.semantics.tokens)

def _assert_empty_atomic_initialization_and_wide_values():
    f=AArch64EmissionFragments(capture_semantics=True)
    try:
        assert flat.initialize_private_packed_lanes(f)
        for a in lanes(f):
            assert flat.is_packed_host_lane(a._values)
            assert a._length==len(a._values)==0
            values=[-(1<<63),(1<<63)-1,4294967295,-1]
            a.extend_list(values)
            before=len(a)
            with pytest.raises(OverflowError):a.append4(4,5,1<<63,6)
            a.truncate(before)
            assert a.diagnostic_values()==values
            a.clear()
            assert len(a._values)==0
        for value in (-(1<<63),(1<<63)-1,(1<<64)-1,-((1<<64)-1)):
            token=semantic_immediate_token(value)
            assert semantic_immediate_value(token)==value
            f.semantics.append_token(token.first,token.second,token.third,token.fourth)
    finally:f.close()

def _assert_initial_rejection_preserves_all_backings(monkeypatch,case):
    f=AArch64EmissionFragments(capture_semantics=True)
    try:
        if case=="nonempty":f.records.append(9)
        if case=="debug":f.semantics.verify_each=True
        if case=="foreign":f.records._values=type("CustomList",(list,),{})()
        if case=="observer":monkeypatch.setattr(CompilerIntArena,"append4",lambda *a:None)
        if case=="allocate":
            class FailingLane(flat.PackedHostLane):
                count=0
                def __new__(cls,*args):
                    cls.count+=1
                    if cls.count==2:raise MemoryError("test")
                    return super().__new__(cls,*args)
            monkeypatch.setattr(flat,"PackedHostLane",FailingLane)
        before=[a._values for a in lanes(f)]
        assert not flat.initialize_private_packed_lanes(f)
        assert all(a._values is p for a,p in zip(lanes(f),before))
    finally:f.close()

def _assert_full_packed_producer_and_canonical_no_change_parity(rewrite):
    states=[]
    for packed in (False,True):
        mem.begin_direct_instruction_capture(capture_semantics=True)
        sink=arm._NativeAArch64Emission(optimize=True,owned_stack_windows=True)
        try:
            f=sink.fragments
            if packed:assert flat.initialize_private_packed_lanes(f)
            sink.append_code_directive(arm.EMISSION_DIRECTIVE_TEXT_SECTION)
            fill(sink,rewrite=rewrite)
            if packed:
                assert all(flat.is_packed_host_lane(a._values) for a in lanes(f))
                sink._owns_window_mask=True
                sink._span_owner_transfer=permit(sink)
                sink._peephole_boundary_retirement=pee._PeepholeBoundaryRetirement(f)
            sink.finish_optimized_instructions(set(),[])
            assert f.closed
            states.append(physical_state(sink))
        finally:
            sink.close()
            mem.end_direct_instruction_capture()
    assert states[0]==states[1]
