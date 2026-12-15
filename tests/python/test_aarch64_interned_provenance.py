"""Selected provenance is immutable identity; ordered occurrences stay distinct."""
import pytest
from pcc.backend import self_backend_aarch64_darwin as arm
from pcc.backend import self_backend_aarch64_darwin_mem as mem
from pcc.backend import self_backend_aarch64_semantics as sem
from pcc.backend import self_backend_aarch64_host_flat_sequence as flat
from pcc.backend.self_backend_aarch64_typed_pass_context import TypedPassContext
from pcc.backend.self_backend_value_arena import CompilerIntArena
from pcc.backend.native_object import encode_native_object_from_sections
from pcc.backend.arm64_encode import EncodeError


def _capture(shared, packed, verify_each=False):
    from pcc.backend.self_backend_aarch64_typed_peepholes import _SpanOwnerTransfer
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink=arm._NativeAArch64Emission(optimize=True,owned_stack_windows=packed)
    try:
        if packed:
            sink._owns_window_mask=True
            sink._span_owner_transfer=_SpanOwnerTransfer(sink.fragments.spans)
            sink._span_owner_transfer.flat_sequence=True
            assert flat.initialize_private_packed_lanes(sink.fragments)
            assert flat.begin_private_module_ids(sink)
        if shared:sink._bind_shared_direct_capture()
        sink.append_code_directive(arm.EMISSION_DIRECTIVE_TEXT_SECTION)
        for n in range(2):
            sink.append_label("_function_"+str(n))
            # Same fixed word / token shape repeated, different dynamic
            # stackmap anchors and function labels. Never dedup event PCs.
            for i in range(4):
                sink.append(mem.emitted_move_register_line("x0","x19"))
                sink.append(mem.emitted_memory_instruction_line("ldur","x1","x29",-16))
                sink.append(mem.emitted_memory_instruction_line("ldur","x2","x29",-8))
                sink.append(mem.emitted_direct_call_line("_callee"))
                sink.append_label("L_pcc_smap_"+str(n)+"_"+str(i))
                sink.append(mem.emitted_move_register_line("x19","x0"))
                # Identical word may have different selected provenance.
                sink.append(mem.emitted_move_register_line("x0","fp"))
                sink.append(mem.emitted_move_register_line("x0","x29"))
                sink.append(mem.emitted_memory_instruction_line("ldr","x1","x2",0,explicit_offset=False))
                sink.append(mem.emitted_memory_instruction_line("ldr","x1","x2",0,explicit_offset=True))
                sink.append(mem.emitted_indirect_branch_line("blr","x12"))
                sink.append_label("L_pcc_smap_call_"+str(n)+"_"+str(i))
                # Every admitted producer shape has a repeated occurrence.
                sink.append(mem.emitted_register_offset_memory_line("ldr","x0","x1","x2",3))
                sink.append(mem.emitted_movewide_instruction_line("movz","x0",7,16,True))
                sink.append(mem.emitted_addsub_register_line("add","x0","x1","x2"))
                sink.append(mem.emitted_addsub_immediate_line("sub","x0","x1",8))
                sink.append(mem.emitted_compare_register_line("x0","x1"))
                sink.append(mem.emitted_compare_immediate_line("x0",0))
                sink.append(mem.emitted_cset_line("w0","eq"))
                sink.append(mem.emitted_frame_pair_line(False))
                sink.append(mem.emitted_page_line("x9","_global"))
                sink.append(mem.emitted_pageoff_memory_line("ldr","x0","x9","_global"))
                for got in (False, True):
                    for line in mem.emitted_global_address_lines("x9", "_global", got):
                        sink.append(line)
                sink.append(mem.emitted_scalar_register_line("add","x11","x9","x10",explicit_shift=True))
                sink.append(mem.emitted_scalar_immediate_line("and","x9","x9",0xfffffffffffffff0,radix=16))
                sink.append(mem.emitted_atomic_instruction_line("ldaxr","x11","x9"))
                sink.append(mem.emitted_atomic_instruction_line("stlxr","w13","x9","x12"))
                sink.append(mem.emitted_system_register_line("mrs","x17","tpidr_el0"))
                sink.append(mem.emitted_pair_instruction_line("stp","x0","x1","x9",0,explicit_offset=True))
                sink.append(mem.emitted_vector_instruction_line("cnt",10,10))
            sink.append(mem.emitted_fixed_instruction_line("ret"))
            sink.release_captured_function()
        if packed:flat.commit_private_module_ids(sink)
        # Exercise the record-by-record debug semantic validator on the
        # actual interned event sequence, not just on a fallback producer.
        if verify_each:
            sink.fragments.semantics.verify_each=True
        ctx=TypedPassContext(sink.fragments,sink.fragments.semantics)
        ids=ctx.read_span(sink.module_span)
        rows=[]
        for rid in ids:
            r=ctx.record(rid)
            first=r.first
            fourth=r.fourth
            if r.second==arm.EMISSION_RECORD_LABEL:
                first=sink.fragments.symbol_names[first]
            if fourth>=0:fourth=sink.fragments.symbol_names[fourth]
            tokens=[]
            for kind,value,a,b in ctx.operands(rid):
                if kind==sem.TOKEN_SYMBOL:value=sink.fragments.symbol_names[value]
                tokens.append((kind,value,a,b))
            rows.append((first,r.second,r.third,fourth,ctx.opcode(rid),tokens))
        physical=len(sink.fragments.records)//4
        if shared:
            assert len(ids)>physical
            assert len(set(ids))==physical
            assert rows.count(rows[2])>1
        else:
            assert len(ids)==physical
        sink.finish_optimized_instructions(set(),[])
        sink.builder.finalize_text_layout()
        offsets=sink.builder.text_label_offsets()
        sections,undefined=sink.builder.finish()
        return rows,encode_native_object_from_sections(sections,undefined=undefined),offsets,physical
    finally:
        sink.close();mem.end_direct_instruction_capture()


@pytest.mark.parametrize("packed",(False,True))
def test_repeated_ids_keep_identical_typed_rows_pco_and_stackmap_pcs(packed):
    baseline=_capture(False,packed)
    candidate=_capture(True,packed)
    assert baseline[:3]==candidate[:3]
    assert candidate[3]<baseline[3]


def test_repeated_ids_pass_debug_semantic_verification_on_actual_interned_sequence():
    baseline = _capture(False, False, verify_each=True)
    candidate = _capture(True, False, verify_each=True)
    assert baseline[:3] == candidate[:3]
    assert candidate[3] < baseline[3]


def test_direct_calls_reuse_the_symbol_without_aliasing_page_references():
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink = arm._NativeAArch64Emission(optimize=True)
    try:
        sink._bind_shared_direct_capture()
        for name in ("_callee", "_second", "_callee"):
            sink.append(mem.emitted_direct_call_line(name))
            sink.append(mem.emitted_page_line("x9", name))
        assert "_callee" in mem._DIRECT_MODULE_SELECTED_CACHE
        assert len(sink.fragments.records) // 4 == 4
        assert sink.direct_records._length == 6
        sink.release_captured_function()
    finally:
        sink.close()
        mem.end_direct_instruction_capture()


def test_cache_bound_and_owner_scope(monkeypatch):
    monkeypatch.setattr(mem,"_DIRECT_MODULE_SELECTED_CACHE_LIMIT",1)
    for cycle in range(2):
        mem.begin_direct_instruction_capture(capture_semantics=True)
        sink=arm._NativeAArch64Emission(optimize=True)
        try:
            sink._bind_shared_direct_capture()
            sink.append(mem.emitted_move_register_line("x0","x1"))
            assert len(mem._DIRECT_MODULE_SELECTED_CACHE)==1
            sink.append(mem.emitted_move_register_line("x2","x3"))
            sink.append(mem.emitted_move_register_line("x2","x3"))
            sink.append(mem.emitted_move_register_line("x0","x1"))
            assert len(sink.fragments.records)//4==3
            assert sink.direct_records._length==4
            sink.release_captured_function()
        finally:
            sink.close();mem.end_direct_instruction_capture()
        assert mem._DIRECT_MODULE_SELECTED_CACHE is None


def test_pending_hit_rollback_and_no_invalid_shape_admission(monkeypatch):
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink=arm._NativeAArch64Emission(optimize=True)
    try:
        sink._bind_shared_direct_capture()
        sink.append(mem.emitted_move_register_line("x0","x1"))
        before=sink.direct_records._length
        rows=sink.fragments.records._length
        tokens=sink.fragments.semantics.tokens._length
        with pytest.raises(EncodeError):
            mem.emitted_move_register_line("x0","w1")
        assert (sink.direct_records._length,sink.fragments.records._length,sink.fragments.semantics.tokens._length)==(before,rows,tokens)
        original=CompilerIntArena.append
        def fail_after_append(self,value):
            original(self,value)
            if self is sink.direct_records:raise MemoryError("test pending")
        with monkeypatch.context() as patch:
            patch.setattr(CompilerIntArena,"append",fail_after_append)
            with pytest.raises(MemoryError,match="test pending"):
                mem.emitted_move_register_line("x0","x1")
        assert sink.direct_records._length==before
        sink.append(mem.emitted_move_register_line("x0","x1"))
        assert sink.fragments.records._length==rows
        sink.release_captured_function()
    finally:
        sink.close();mem.end_direct_instruction_capture()


def test_cache_admission_failure_keeps_commit():
    class NoSpace(dict):
        def __setitem__(self,key,value):raise MemoryError("cache full")
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink=arm._NativeAArch64Emission(optimize=True)
    try:
        sink._bind_shared_direct_capture()
        mem._DIRECT_MODULE_SELECTED_CACHE=NoSpace()
        sink.append(mem.emitted_move_register_line("x0","x1"))
        sink.append(mem.emitted_move_register_line("x0","x1"))
        assert sink.fragments.records._length==8
        assert sink.direct_records._length==2
        sink.release_captured_function()
    finally:
        sink.close();mem.end_direct_instruction_capture()


@pytest.mark.parametrize("count", [8, 32, 128])
def test_address_pair_keeps_each_occurrence_and_rolls_back_the_pending_ids(monkeypatch, count):
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink = arm._NativeAArch64Emission(optimize=True)
    try:
        sink._bind_shared_direct_capture()
        for i in range(count):
            for line in mem.emitted_global_address_lines("x8", "_data", bool(i % 2)):
                sink.append(line)
        assert sink.fragments.records._length == 4 * 4
        assert sink.direct_records._length == 2 * count
        assert sink.direct_records._values == [0, 1, 2, 3] * (count // 2)
        original = CompilerIntArena.append2

        def fail_after_write(arena, first, second):
            original(arena, first, second)
            if arena is sink.direct_records:
                raise MemoryError("pending address pair")

        with monkeypatch.context() as patch:
            patch.setattr(CompilerIntArena, "append2", fail_after_write)
            with pytest.raises(MemoryError, match="pending address pair"):
                mem.emitted_global_address_lines("x8", "_data", False)
        assert sink.direct_records._length == 2 * count
        assert sink.direct_records._values == [0, 1, 2, 3] * (count // 2)
        sink.release_captured_function()
    finally:
        sink.close()
        mem.end_direct_instruction_capture()


def test_address_capture_rechecks_composite_operands_and_undoes_partial_records():
    mem.begin_direct_instruction_capture(capture_semantics=True)
    sink = arm._NativeAArch64Emission(optimize=True)
    try:
        sink._bind_shared_direct_capture()
        owner = sink.fragments.semantics
        with pytest.raises(EncodeError, match="address is truncated"):
            mem._capture_direct_instruction(
                0, mem.EMITTED_INSTRUCTION_SCALAR, 0, -1, "ldr",
                [mem.CompilerInt4(sem.TOKEN_ADDRESS, sem.ADDRESS_BASE, 1, 0)],
            )
        assert not any(map(len, [sink.direct_records, sink.fragments.records,
                                 owner.headers, owner.tokens]))
    finally:
        sink.close()
        mem.end_direct_instruction_capture()
