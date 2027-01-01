"""Inline error edge conditions free their stack slots at their last use.

The kernel records an inline edge's condition use at trigger + 1, which no
instruction use list names, so stack preparation never freed it: every call
site's condition held its own slot for the rest of the function and every
block end re-sorted all of them. With inline edges on, prepare_layout of the
prior gate went 22.8 s -> 86.5 s under pcc1 (hashlib 0.12 s -> 1.44 s on the
host).
"""
from __future__ import annotations

import re
from pathlib import Path

from pcc.backend.self_backend_aarch64_darwin import (
    _aggregate_returned_indirect,
    _aggregate_returned_indirect_indexed,
)
from pcc.backend.self_backend_prepare import prepare_parsed_module_for_target
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.type_infer import infer_module


def _operand_kernel(tmp_path, monkeypatch, body):
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "chain.py"
    source.write_text("def chain(f, x):\n" + body + "    return x\n")
    modules, exports, derived = build_closed_world_context([str(source)], ["chain"])
    typed = infer_module(modules[-1], external_exports=exports, derived_class_map=derived)
    codegen = L1CodeGen(typed, ir_scaffold_mode="on")
    codegen.module.triple = "arm64-apple-darwin"
    codegen.generate(typed)
    prepared = prepare_parsed_module_for_target(
        codegen._direct_indexed_module,
        aggregate_returned_indirect=_aggregate_returned_indirect,
        aggregate_returned_indirect_indexed=_aggregate_returned_indirect_indexed,
        materialize_legacy_slots=False,
    )
    from pcc.backend.self_backend_precise_stackmaps import build_stack_map_plans
    build_stack_map_plans(prepared.functions, prepared.globals_, target="aarch64-darwin")
    return next(fn.indexed_kernel for fn in prepared.functions if fn.name.endswith("_chain"))


def _blocks(kernel, prefix):
    return sum(name.startswith(prefix) for name in kernel.block_names)


def test_sibling_statements_share_only_retired_operand_storage(tmp_path, monkeypatch):
    statement = "        x = f(f(x), f(x))\n"
    single, repeated = (
        _operand_kernel(tmp_path, monkeypatch,
                        "    try:\n" + statement * count + "    except ValueError:\n        x = f\n")
        for count in (1, 16)
    )
    for prefix in ("call.slot.cleanup.", "err.frame.land."):
        assert _blocks(single, prefix) > 0
        assert _blocks(repeated, prefix) == _blocks(single, prefix)


def test_the_error_exit_empties_the_operand_cells_of_every_call(tmp_path, monkeypatch):
    """Where nothing catches the error, no edge has a program of its own."""
    statement = "    x = f(f(x), f(x))\n"
    single, repeated = (
        _operand_kernel(tmp_path, monkeypatch, statement * count) for count in (1, 16)
    )
    for kernel in (single, repeated):
        assert _blocks(kernel, "call.slot.cleanup.") == 0
        assert _blocks(kernel, "err.frame.land.") == 1


def test_direct_attribute_and_status_checks_keep_the_hot_block(tmp_path, monkeypatch):
    kernel = _operand_kernel(tmp_path, monkeypatch, "    x = f(x.attr)\n    x = x.attr\n")
    assert any(name.startswith("attr.attr.err.") for name in kernel.block_names)
    assert not any(name.startswith(("attr.attr.ok.", "attr.attr.raise.", "attr.attr.propagate.",
                                    "call.slot.ready.", "call.slot.error.")) for name in kernel.block_names)


def _callees(kernel):
    return [kernel.call_texts[kernel.call_header(call_id).second].lstrip("@")
            for call_id in range(len(kernel.call_scalars) // 8)]


def test_operands_that_move_between_cells_are_not_checked(tmp_path, monkeypatch):
    """A move or a copy between two cells of one call cannot fail."""
    kernel = _operand_kernel(tmp_path, monkeypatch, "    y = [x]\n    x = f(y, f(y, x))\n")
    callees = _callees(kernel)
    assert "py_incref" in callees
    assert not {"pcc_gc_root_move", "pcc_gc_root_copy_local"} & set(callees)


def test_inline_edge_conditions_reuse_slots_across_call_sites(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "chain.py"
    calls = "".join("    total += int(text)\n" for _ in range(60))
    source.write_text("def chain(text):\n    total = 0\n" + calls + "    return total\n\nprint(chain('1'))\n")
    modules, exports, derived = build_closed_world_context([str(source)], ["chain"])
    typed = infer_module(modules[-1], external_exports=exports, derived_class_map=derived)
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
    codegen.module.triple = "arm64-apple-darwin"
    codegen.generate(typed)
    module = codegen._direct_indexed_module
    assert module.triple == "arm64-apple-darwin"
    prepared = prepare_parsed_module_for_target(
        module,
        aggregate_returned_indirect=_aggregate_returned_indirect,
        aggregate_returned_indirect_indexed=_aggregate_returned_indirect_indexed,
        materialize_legacy_slots=False,
    )
    function = next(fn for fn in prepared.functions if fn.name.endswith("_chain"))
    kernel = function.indexed_kernel
    offsets = []
    for block_id in range(len(kernel.block_names)):
        span = kernel.inline_error_edge_span(block_id)
        for edge_id in range(span.first, span.first + span.second):
            offsets.append(kernel.value_slot_offset(kernel.inline_error_edge_condition(edge_id)))
    assert len(offsets) >= 60
    assert len(set(offsets)) <= 4, sorted(set(offsets))


def test_error_edges_branch_on_the_compare_itself(tmp_path, monkeypatch):
    from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_lines

    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "chain.py"
    source.write_text("def chain(f, x):\n    x = f(f(x), x.attr)\n    return x[f(1)]\n")
    modules, exports, derived = build_closed_world_context([str(source)], ["chain"])
    typed = infer_module(modules[-1], external_exports=exports, derived_class_map=derived)
    codegen = L1CodeGen(typed, ir_scaffold_mode="on")
    codegen.module.triple = "arm64-apple-darwin"
    codegen.generate(typed)
    text = "\n".join(emit_aarch64_darwin_indexed_lines(codegen._direct_indexed_module))
    checks = re.findall(r"  bl _py_err_occurred\n(.*)\n", text[text.index("\n_user_chain_chain:"):])
    assert len(checks) >= 4
    for check in checks:
        # Neither an i1 nor its stack slot stands between the two.
        assert check.startswith("  cbnz x0, "), check


def test_landing_slot_reads_the_current_first_complete_pair():
    from pcc.backend.self_backend_kernel import IndexedFunctionKernel
    from pcc.backend.self_backend_value_arena import CompilerIntArena

    kernel = IndexedFunctionKernel.__new__(IndexedFunctionKernel)
    kernel.error_landing_slots_known = False
    landings = kernel.error_landing_scalars = CompilerIntArena()
    try:
        landings.extend_list([8, 13, 7, -1, 8, 27, 5])
        assert kernel.inline_error_landing_slot(8) == 13
        assert kernel.inline_error_landing_slot(5) == -1
        landings.set_unchecked(0, 6)
        assert kernel.inline_error_landing_slot(8) == 27
        landings.set_unchecked(5, 31)
        assert kernel.inline_error_landing_slot(8) == 31
    finally:
        landings.close()


def test_landings_of_a_finished_function_are_found_without_reading_the_pairs(monkeypatch):
    from pcc.backend.self_backend_kernel import IndexedFunctionKernel
    from pcc.backend.self_backend_value_arena import CompilerIntArena

    kernel = IndexedFunctionKernel.__new__(IndexedFunctionKernel)
    kernel.error_landing_slots_known = False
    landings = kernel.error_landing_scalars = CompilerIntArena()
    try:
        landings.extend_list([8, 13, 7, -1, 8, 27, 5])
        kernel.index_error_landings()
        monkeypatch.setattr(CompilerIntArena, "first_pair_value", None)
        monkeypatch.setattr(CompilerIntArena, "get2_unchecked", None)
        assert [kernel.inline_error_landing_slot(block) for block in (8, 7, 5, 9)] == [13, -1, -1, -1]
    finally:
        landings.close()


def test_landing_slot_preserves_observed_pair_reads(monkeypatch):
    from pcc.backend.self_backend_kernel import IndexedFunctionKernel
    from pcc.backend.self_backend_value_arena import CompilerInt2, CompilerIntArena

    kernel = IndexedFunctionKernel.__new__(IndexedFunctionKernel)
    kernel.error_landing_slots_known = False
    kernel.error_landing_scalars = CompilerIntArena()
    try:
        kernel.error_landing_scalars.append2(8, 13)
        monkeypatch.setattr(CompilerIntArena, "get2_unchecked", lambda arena, index: CompilerInt2(7, 19))
        assert kernel.inline_error_landing_slot(8) == -1
        assert kernel.inline_error_landing_slot(7) == 19
    finally:
        kernel.error_landing_scalars.close()


def test_payload_free_edges_skip_lookup_only_after_verification(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import pytest

    from pcc.backend import BackendUnavailable
    from pcc.backend import self_backend_aarch64_darwin_terminators as arm
    from pcc.backend import self_backend_x86_64_linux as x86
    from pcc.backend.self_backend_kernel import INLINE_ERROR_EDGE_WIDTH, IndexedFunctionKernel
    from pcc.backend.self_backend_verify import _verify_inline_error_edge_shape

    kernel = _operand_kernel(tmp_path, monkeypatch, "    x = f(f(x), f(x))\n    del x.attr\n")
    func = SimpleNamespace(name="chain", aarch64_fused_branch_values=set())
    edges = range(len(kernel.error_edge_scalars) // INLINE_ERROR_EDGE_WIDTH)
    direct = next(e for e in edges if kernel.inline_error_edge_payload(e) == -1)
    shared = next(e for e in edges if kernel.inline_error_edge_payload(e) >= 0)
    original = IndexedFunctionKernel.inline_error_landing_slot
    reads = []

    def read(self, block):
        reads.append(block)
        return original(self, block)

    monkeypatch.setattr(IndexedFunctionKernel, "inline_error_landing_slot", read)
    monkeypatch.setattr(arm, "materialize_scalar_value_indexed", lambda *a, **k: [])
    monkeypatch.setattr(x86, "_materialize_value", lambda *a, **k: [])
    cold = []
    assert arm.emit_inline_error_edge_indexed(
        func, kernel=kernel, edge_id=direct, module_symbols=None, cold_lines=cold,
    )
    assert arm.emit_inline_error_stub_indexed(func, kernel, direct) == []
    assert x86._emit_indexed_error_edge(func, kernel, direct, cold)
    assert not cold and not reads
    assert arm.emit_inline_error_edge_indexed(
        func, kernel=kernel, edge_id=shared, module_symbols=None, defer_cold_stub=True,
    )
    assert reads == [kernel.inline_error_edge_target(shared)]

    # A missing payload at a real landing must still be rejected.
    kernel.error_edge_scalars.set_unchecked(shared * INLINE_ERROR_EDGE_WIDTH + 6, -1)
    with pytest.raises(BackendUnavailable, match="carries no payload"):
        _verify_inline_error_edge_shape(func, kernel)


def test_native_pair_scan_borrows_one_base_and_loads_only_the_hit(monkeypatch):
    from pcc.backend import self_backend_value_arena as storage
    from pcc.backend.self_backend_kernel import IndexedFunctionKernel

    kernel = IndexedFunctionKernel.__new__(IndexedFunctionKernel)
    kernel.error_landing_slots_known = False
    arena = kernel.error_landing_scalars = storage.CompilerIntArena()
    bases, reads, data = [], [], []

    def address(bits):
        bases.append(bits)
        return bits

    def load(base, offset):
        assert base == 4096 and offset % 8 == 0
        reads.append(offset // 8)
        return data[offset // 8]

    monkeypatch.setattr(storage, "int_to_ptr", address)
    monkeypatch.setattr(storage, "load_i64", load)
    try:
        arena._address = 4096
        for count in (16, 64, 256):
            data = [v for i in range(count) for v in (count - i, i + 10)]
            data.extend((1, 3000, 0))  # duplicate key and an incomplete record
            arena._length = len(data)
            for target in (0, 1, count, count + 1):
                reads.clear()
                bases.clear()
                first = next((i for i in range(len(data) // 2) if data[i * 2] == target), None)
                expected = -1 if first is None else data[first * 2 + 1]
                assert kernel.inline_error_landing_slot(target) == expected
                limit = (len(data) // 2 if first is None else first + 1) * 2
                assert bases == [4096]
                assert reads == list(range(0, limit, 2)) + ([] if first is None else [limit - 1])
    finally:
        arena._address = 0
        arena.close()
