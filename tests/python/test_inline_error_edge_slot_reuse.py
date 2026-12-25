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
    monkeypatch.setenv("PCC_DIRECT_INLINE_ERROR_EDGE_CAPTURE", "1")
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


def test_sibling_statements_share_only_retired_operand_storage(tmp_path, monkeypatch):
    statement = "    x = f(f(x), f(x))\n"
    single = _operand_kernel(tmp_path, monkeypatch, statement)
    repeated = _operand_kernel(tmp_path, monkeypatch, statement * 16)
    for prefix in ("call.slot.cleanup.", "err.frame.land."):
        count = sum(name.startswith(prefix) for name in single.block_names)
        assert count > 0
        assert sum(name.startswith(prefix) for name in repeated.block_names) == count


def test_direct_attribute_and_status_checks_keep_the_hot_block(tmp_path, monkeypatch):
    kernel = _operand_kernel(tmp_path, monkeypatch, "    x = f(x.attr)\n    x = x.attr\n")
    assert any(name.startswith("call.slot.error.") for name in kernel.block_names)
    assert any(name.startswith("attr.attr.err.") for name in kernel.block_names)
    assert not any(name.startswith(("attr.attr.ok.", "attr.attr.raise.", "attr.attr.propagate.",
                                    "call.slot.ready.")) for name in kernel.block_names)


def test_inline_edge_conditions_reuse_slots_across_call_sites(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("PCC_DIRECT_INLINE_ERROR_EDGE_CAPTURE", "1")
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
    monkeypatch.setenv("PCC_DIRECT_INLINE_ERROR_EDGE_CAPTURE", "1")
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


def test_landing_slot_preserves_observed_pair_reads(monkeypatch):
    from pcc.backend.self_backend_kernel import IndexedFunctionKernel
    from pcc.backend.self_backend_value_arena import CompilerInt2, CompilerIntArena

    kernel = IndexedFunctionKernel.__new__(IndexedFunctionKernel)
    kernel.error_landing_scalars = CompilerIntArena()
    try:
        kernel.error_landing_scalars.append2(8, 13)
        monkeypatch.setattr(CompilerIntArena, "get2_unchecked", lambda arena, index: CompilerInt2(7, 19))
        assert kernel.inline_error_landing_slot(8) == -1
        assert kernel.inline_error_landing_slot(7) == 19
    finally:
        kernel.error_landing_scalars.close()
