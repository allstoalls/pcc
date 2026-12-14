"""Bounded finalization receipts, unchanged output, and emitted-program witnesses.

These are diagnostic/correctness checks, not Stage2 or performance measurements.
"""

import ast
import copy
import os
from pathlib import Path
import subprocess
import sys
import types

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend import indexed_phase_timing as timing


ROOT = Path(__file__).resolve().parents[2]
EMITTER = "pcc/backend/self_backend_aarch64_darwin.py"
PHASES = ("prepare", "layout", "stackmaps", "unwind", "dwarf", "sections")
TYPED_PHASES = (
    "typed_validate", "typed_peephole_validate",
    "typed_forward_adjacent_stack_store_load",
    "typed_forward_one_intervening_stack_store_load",
    "typed_fold_zero_store_source", "typed_fold_mov_store_source",
    "typed_fold_zero_compare_immediate", "typed_fold_mov_compare_source",
    "typed_fold_mov_zero_branch_source", "typed_fold_mov_arith_self_update",
    "typed_fold_scratch_def_into_move", "typed_fold_mov_mov_chain",
    "typed_fold_zero_test_branch", "typed_fold_forwarded_cset_branch",
    "typed_fold_cset_zero_branch", "typed_drop_dead_cset_branch_stores",
    "typed_fold_sign_extending_load",
    "typed_cfg_proofs", "typed_thread_trampoline_branches",
    "typed_fold_cond_branch_to_fallthrough",
    "typed_drop_fallthrough_uncond_branches",
    "typed_drop_unreferenced_empty_local_labels",
    "typed_elide_dead_tlv_resolver_saves",
    "typed_pair_adjacent_aarch64_64bit_memory_ops",
    "typed_drop_loop_separator_nops", "typed_publish",
)
TARGETS = ("arm64-apple-darwin23.6.0", "aarch64-unknown-linux-gnu")


class DiagnosticAbort(BaseException):
    pass


class Sink:
    def __init__(self, fault=None):
        self.fault = fault
        self.lines = []

    def write(self, text):
        self.lines.append(text)
        if self.fault == "write":
            raise DiagnosticAbort("diagnostic write")

    def flush(self):
        if self.fault == "flush":
            raise DiagnosticAbort("diagnostic flush")


def _rows(text):
    lines = text.splitlines()
    assert all(line.startswith("pcc coarse phase ") for line in lines)
    return [dict(part.split("=", 1) for part in line.split()[3:]) for line in lines]


def _expected_finalization_events(*, linux, optimize):
    events = []
    for phase in PHASES:
        if phase == "unwind" and linux:
            continue
        events.append((phase, "begin", "backend_finalize"))
        if phase == "prepare" and optimize:
            events.extend((child, event, "prepare") for child in TYPED_PHASES
                          for event in ("begin", "complete"))
        events.append((phase, "complete", "backend_finalize"))
    return events


def _check_finalization_receipts(rows, *, linux, optimize, module):
    # Require the complete nested protocol, never filter away child obligations.
    assert timing._AARCH64_TYPED_PHASES == TYPED_PHASES
    assert [(row["phase"], row["event"], row["parent"]) for row in rows] == (
        _expected_finalization_events(linux=linux, optimize=optimize)
    )
    for row in rows:
        assert row["scope"] == "backend_finalize" and row["module"] == module
        assert row["clock_ok"] == "1"
        assert ("duration_ns" in row) is (row["event"] == "complete")
        if row["event"] == "complete":
            assert int(row["duration_ns"]) >= 0


@pytest.mark.parametrize("damage", (
    "missing_child", "duplicate_child", "reordered_child", "wrong_parent",
    "wrong_scope", "wrong_module", "failed_clock", "begin_duration",
    "missing_duration", "unexpected_child",
))
def test_finalization_receipt_oracle_rejects_incomplete_or_wrong_children(damage):
    rows = []
    for phase, event, parent in _expected_finalization_events(linux=False, optimize=True):
        row = dict(scope="backend_finalize", phase=phase, event=event,
                   parent=parent, module="fixture", clock_ok="1")
        if event == "complete":
            row["duration_ns"] = "0"
        rows.append(row)
    _check_finalization_receipts(rows, linux=False, optimize=True, module="fixture")
    if damage == "missing_child":
        del rows[1:3]
    elif damage == "duplicate_child":
        rows[1:1] = [dict(row) for row in rows[1:3]]
    elif damage == "reordered_child":
        rows[1:5] = rows[3:5] + rows[1:3]
    elif damage == "wrong_parent":
        rows[1]["parent"] = "backend_finalize"
    elif damage == "wrong_scope":
        rows[1]["scope"] = "assembly"
    elif damage == "wrong_module":
        rows[1]["module"] = "other"
    elif damage == "failed_clock":
        rows[1]["clock_ok"] = "0"
    elif damage == "begin_duration":
        rows[1]["duration_ns"] = "0"
    elif damage == "missing_duration":
        del rows[2]["duration_ns"]
    else:
        rows[1]["phase"] = "typed_unexpected"
    with pytest.raises(AssertionError):
        _check_finalization_receipts(rows, linux=False, optimize=True, module="fixture")


def _source_function(name):
    tree = ast.parse((ROOT / EMITTER).read_text())
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)


def _tail():
    function = _source_function("_emit_prepared_aarch64_darwin_lines_active")
    index = next(index for index, node in enumerate(function.body)
                 if isinstance(node, ast.For) and ast.unparse(node.iter) == "stack_map_plans.values()")
    body = function.body[index - 1:index + 2]
    assert ast.unparse(body[0].test) == "phase_timing is not None"
    assert ast.unparse(body[2].test) == "native_sink is not None"
    return body


def _compile_body(body, namespace):
    function = ast.parse("def invoke():\n    pass\n").body[0]
    function.body = copy.deepcopy(body)
    tree = ast.Module(body=[function], type_ignores=[])
    exec(compile(ast.fix_missing_locations(tree), "<production finalization tail>", "exec"), namespace)
    return namespace["invoke"]


# Frozen before adding receipts. This guards operation order, aliases and the
# original aggregate start/add placement, not just the names of mock callbacks.
_LEGACY_TAIL = '''
if phase_timing is not None:
    phase_start = phase_timing.start()
# All function bodies and native captures have finished. Retire only the
# private plans' emission storage before final layout/metadata allocate.
# Keep the eager planning and callback order: callbacks or repeated names
# can make a later body reuse an earlier dictionary entry. Record/root
# metadata and exceptional labels remain live for the final consumers.
for plan in stack_map_plans.values():
    if plan.packed_records is not None:
        plan.packed_records.retire_emission_state()
if native_sink is not None:
    if (
        structured_sections is None or structured_counts is None
        or native_undefined is None or native_fallback_lines is None
    ):
        raise BackendUnavailable("native text emission sinks are incomplete")
    if optimize:
        metadata_labels: set[str] = set()
        for func in functions:
            plan = stack_map_plans[func.name]
            packed = plan.packed_records
            if packed is not None:
                exceptional_blocks = packed.exceptional_blocks
            else:
                exceptional_blocks = [record.exceptional_block for record in plan.records]
            for exceptional_block in exceptional_blocks:
                if exceptional_block:
                    metadata_labels.add(_block_label(func.name, exceptional_block))
        native_sink.finish_optimized_instructions(metadata_labels, cold_fallthrough_edges)
    native_sink.builder.finalize_text_layout()
    target_offsets = native_sink.builder.text_label_offsets()
    if functions:
        if emit_stack_map_tables:
            ordered_native_plans = tuple(stack_map_plans[func.name] for func in functions)
            structured_sections.append(build_aarch64_stack_map_section(
                [], ordered_native_plans,
                function_symbol=_function_symbol, block_label=_block_label,
                target_offsets=target_offsets,
            ))
        else:
            for func in functions:
                packed_records = stack_map_plans[func.name].packed_records
                if packed_records is not None:
                    packed_records.close()
        if close_native_tables:
            for func in functions:
                get_indexed_function_kernel(func).close_native_tables()
    if not is_aarch64_linux_triple(triple):
        native_sink.extend(_append_compact_unwind(
            [], functions, _MODULE_SYMBOLS, target_offsets,
            native_sink.builder.text_size(),
        ))
    structured_sections.extend(build_dwarf_sections(debug_plans, target_offsets))
    native_sink.append(".subsections_via_symbols")
    sections, undefined = native_sink.builder.finish(structured_sections)
    structured_sections.clear()
    structured_sections.extend(sections)
    native_undefined.extend(undefined)
    native_fallback_lines.extend(native_sink.fallback_lines)
    structured_counts.extend([
        native_sink.structured_count, len(native_sink.fallback_lines),
        native_sink.unscaled_count, native_sink.move_count,
        native_sink.call_count, native_sink.direct_count,
        native_sink.fragment_record_count,
    ])
    if phase_timing is not None:
        phase_timing.add(7, phase_start)
    return []
'''


def test_receipt_erasure_restores_exact_legacy_tail_and_never_times_loops():
    body = _tail()

    class EraseReceipts(ast.NodeTransformer):
        def __init__(self):
            self.timer_forwards = 0

        def visit_Call(self, node):
            if (isinstance(node.func, ast.Attribute)
                    and ast.unparse(node.func) == "native_sink.finish_optimized_instructions"):
                # Only the same timer may cross this diagnostic-only boundary.
                # Keep the frozen legacy operation/argument oracle untouched.
                assert len(node.keywords) == 1
                keyword = node.keywords[0]
                assert keyword.arg == "phase_timing"
                assert isinstance(keyword.value, ast.Name) and keyword.value.id == "phase_timing"
                self.timer_forwards += 1
                node.keywords = []
            return self.generic_visit(node)

        def visit_Expr(self, node):
            if _receipt_call(node.value):
                return None
            return self.generic_visit(node)

        def visit_Assign(self, node):
            if _receipt_call(node.value):
                return None
            return self.generic_visit(node)

        def visit_If(self, node):
            node = self.generic_visit(node)
            return node if node.body else None

    def erase(source_body):
        visitor = EraseReceipts()
        erased = visitor.visit(ast.Module(body=copy.deepcopy(source_body), type_ignores=[]))
        assert visitor.timer_forwards == 1
        return erased

    erased = erase(body)
    assert ast.dump(erased, include_attributes=False) == ast.dump(ast.parse(_LEGACY_TAIL), include_attributes=False)
    for keywords in ([], "phase_timing=None", "other=phase_timing",
                     "phase_timing=phase_timing, extra=1"):
        changed = copy.deepcopy(body)
        call = next(node for statement in changed for node in ast.walk(statement)
                    if isinstance(node, ast.Call)
                    and ast.unparse(node.func) == "native_sink.finish_optimized_instructions")
        call.keywords = ast.parse("f(" + keywords + ")").body[0].value.keywords if keywords else []
        with pytest.raises(AssertionError):
            erase(changed)
    changed = copy.deepcopy(body)
    call = next(node for statement in changed for node in ast.walk(statement)
                if isinstance(node, ast.Call)
                and ast.unparse(node.func) == "native_sink.finish_optimized_instructions")
    changed.append(ast.Expr(value=copy.deepcopy(call)))
    with pytest.raises(AssertionError):
        erase(changed)
    calls = [node for stmt in body for node in ast.walk(stmt) if _receipt_call(node)]
    assert sorted((node.args[0].value, node.func.attr) for node in calls if isinstance(node.func, ast.Attribute)) == sorted(
        (phase, method) for phase in PHASES
        for method in ("begin_backend_finalize", "complete_backend_finalize")
    )
    assert sorted((node.args[1].value, node.func.id) for node in calls if isinstance(node.func, ast.Name)) == sorted(
        (phase, method) for phase in ("retire_emission", "metadata_labels")
        for method in ("begin_aarch64_prepare_progress", "complete_aarch64_prepare_progress")
    )
    for stmt in body:
        for node in ast.walk(stmt):
            if isinstance(node, (ast.For, ast.While, ast.comprehension, ast.Try)):
                assert not any(_receipt_call(child) for child in ast.walk(node))
    # No resource observer, new policy, global clock, or function/instruction
    # event was introduced into the production emitter.
    assert "publish_worker_resource" not in ast.unparse(ast.Module(body=body, type_ignores=[]))


def _receipt_call(node):
    return (isinstance(node, ast.Call) and (
        (isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
         and node.func.value.id == "phase_timing"
         and node.func.attr in ("begin_backend_finalize", "complete_backend_finalize"))
        or (isinstance(node.func, ast.Name) and node.func.id in (
            "begin_aarch64_prepare_progress", "complete_aarch64_prepare_progress"))))


def _mock_tail(monkeypatch, *, enabled=True, linux=False, optimize=True, tables=True,
               close=True, empty=False, failure=None, error_type=ValueError, diagnostic_fault=None):
    operations, reads = [], []
    error = error_type("original operation")
    sink = Sink(diagnostic_fault)

    def clock():
        reads.append(None)
        if diagnostic_fault == "clock":
            raise DiagnosticAbort("diagnostic clock")
        return len(reads) * 10

    monkeypatch.setattr(timing, "sys", types.SimpleNamespace(stderr=sink, implementation=sys.implementation))
    monkeypatch.setattr(timing.time, "perf_counter_ns", clock)
    timer = timing.ModulePhaseTiming("fixture.finalize") if enabled else None

    def operation(name):
        operations.append(name)
        if failure == name:
            raise error

    packed = types.SimpleNamespace(
        exceptional_blocks=["error", ""],
        retire_emission_state=lambda: operation("retire"), close=lambda: operation("close"),
    )
    plan = types.SimpleNamespace(packed_records=packed)
    functions = [] if empty else [types.SimpleNamespace(name="probe")]
    offsets, section, dwarf, final, undefined = {}, object(), object(), object(), object()
    sections, native_undefined, fallback, counts = [], [], [], []

    def finish_optimized(metadata_labels, cold_edges, *, phase_timing):
        assert phase_timing is timer
        operation("optimized")
        assert metadata_labels == (set() if empty else {"probe.error"})
        assert cold_edges == []

    def final_offsets():
        operation("offsets")
        return offsets

    def stackmaps(lines, plans, *, function_symbol, block_label, target_offsets):
        operation("stackmaps")
        assert lines == [] and plans == (plan,) and target_offsets is offsets
        return section

    def unwind(lines, funcs, symbols, target_offsets, text_size):
        operation("unwind")
        assert lines == [] and funcs is functions and target_offsets is offsets and text_size == 8
        return ["unwind"]

    def build_dwarf(plans, target_offsets):
        operation("dwarf")
        assert plans == [] and target_offsets is offsets
        return [dwarf]

    def finish(source_sections):
        operation("sections")
        assert source_sections is sections
        assert source_sections == ([section, dwarf] if tables and not empty else [dwarf])
        return [final], [undefined]

    builder = types.SimpleNamespace(
        finalize_text_layout=lambda: operation("layout"), text_label_offsets=final_offsets,
        text_size=lambda: 8, finish=finish,
    )
    native_sink = types.SimpleNamespace(
        builder=builder, finish_optimized_instructions=finish_optimized,
        extend=lambda lines: operation("unwind_extend"),
        append=lambda line: operation("directive"),
        fallback_lines=["fallback"], structured_count=1, unscaled_count=2,
        move_count=3, call_count=4, direct_count=5, fragment_record_count=6,
        close=lambda: operation("sink_close"),
    )
    namespace = dict(
        begin_aarch64_prepare_progress=timing.begin_aarch64_prepare_progress,
        complete_aarch64_prepare_progress=timing.complete_aarch64_prepare_progress,
        phase_timing=timer, native_sink=native_sink, stack_map_plans={} if empty else {"probe": plan},
        structured_sections=sections, structured_counts=counts, native_undefined=native_undefined,
        native_fallback_lines=fallback, optimize=optimize, functions=functions,
        cold_fallthrough_edges=[], emit_stack_map_tables=tables, close_native_tables=close,
        triple=TARGETS[int(linux)], debug_plans=[], _MODULE_SYMBOLS=object(),
        BackendUnavailable=BackendUnavailable, _block_label=lambda owner, label: owner + "." + label,
        _function_symbol=lambda name: name, is_aarch64_linux_triple=lambda triple: linux,
        build_aarch64_stack_map_section=stackmaps, build_dwarf_sections=build_dwarf,
        _append_compact_unwind=unwind,
        get_indexed_function_kernel=lambda func: types.SimpleNamespace(close_native_tables=lambda: operation("native_close")),
    )
    invoke = _compile_body(_tail(), namespace)
    return types.SimpleNamespace(
        invoke=invoke, namespace=namespace, operations=operations, reads=reads, error=error,
        sink=sink, timer=timer, result_lists=(sections, native_undefined, fallback, counts),
        expected_lists=([final], [undefined], ["fallback"], [1, 1, 2, 3, 4, 5, 6]),
    )


@pytest.mark.parametrize("enabled", (False, True))
@pytest.mark.parametrize("linux", (False, True))
@pytest.mark.parametrize("optimize", (False, True))
@pytest.mark.parametrize("tables", (False, True))
@pytest.mark.parametrize("close", (False, True))
@pytest.mark.parametrize("empty", (False, True))
def test_native_tail_keeps_every_mode_order_and_handoff(monkeypatch, enabled, linux, optimize, tables, close, empty):
    run = _mock_tail(monkeypatch, enabled=enabled, linux=linux, optimize=optimize,
                     tables=tables, close=close, empty=empty)
    assert run.invoke() == []
    expected = ([] if empty else ["retire"]) + (["optimized"] if optimize else []) + ["layout", "offsets"]
    if not empty:
        expected += ["stackmaps" if tables else "close"] + (["native_close"] if close else [])
    expected += ([] if linux else ["unwind", "unwind_extend"]) + ["dwarf", "directive", "sections"]
    assert run.operations == expected
    assert run.result_lists == run.expected_lists
    phases = [phase for phase in PHASES if phase != "unwind" or not linux]
    rows = _rows("".join(run.sink.lines))
    assert [(row["phase"], row["event"]) for row in rows] == (
        [(phase, event) for phase in phases for event in ("begin", "complete")] if enabled else []
    )
    if enabled:
        assert len(run.reads) == 2 + 2 * len(phases)
        assert len(run.timer.totals_ns) == 16 and run.timer.totals_ns[7] > 0
        assert all(value == 0 for index, value in enumerate(run.timer.totals_ns) if index != 7)
    else:
        assert run.reads == []


@pytest.mark.parametrize("enabled", (False, True))
@pytest.mark.parametrize("failure,phase", (
    ("retire", "prepare"), ("optimized", "prepare"), ("layout", "layout"),
    ("offsets", "layout"), ("stackmaps", "stackmaps"), ("native_close", "stackmaps"),
    ("unwind", "unwind"), ("dwarf", "dwarf"), ("directive", "sections"), ("sections", "sections"),
))
@pytest.mark.parametrize("error_type", (ValueError, DiagnosticAbort))
@pytest.mark.parametrize("diagnostic_fault", (None, "clock", "write", "flush"))
def test_failure_keeps_original_error_cleanup_and_incomplete_receipt(
    monkeypatch, enabled, failure, phase, error_type, diagnostic_fault,
):
    from pcc.backend import self_backend_aarch64_darwin as emitter

    run = _mock_tail(monkeypatch, enabled=enabled, failure=failure,
                     error_type=error_type, diagnostic_fault=diagnostic_fault)
    # Keep the actual outer factory, fresh capture and sink cleanup. Only the
    # active body substitutes the extracted failure-injection tail. Its mock
    # has no live span arena and cannot model the private owner-transfer grant.
    begin_capture = emitter.begin_direct_instruction_capture
    end_capture = emitter.end_direct_instruction_capture
    close_sink = emitter._NativeAArch64Emission.close
    retained = []

    def begin(**kwargs):
        run.operations.append("capture_begin")
        return begin_capture(**kwargs)

    def end():
        run.operations.append("capture_end")
        return end_capture()

    def close(sink):
        run.operations.append("sink_close")
        return close_sink(sink)

    def active(_prepared, optimize, **kwargs):
        assert optimize and kwargs["phase_timing"] is run.timer
        sink = kwargs["native_sink"]
        carrier = sink._span_owner_transfer
        assert sink._owned_stack_windows
        assert carrier is not None and carrier.valid and carrier.owner is sink.fragments.spans
        retained.append((sink, carrier))
        return run.invoke()

    with monkeypatch.context() as patch:
        patch.setattr(emitter, "begin_direct_instruction_capture", begin)
        patch.setattr(emitter, "end_direct_instruction_capture", end)
        patch.setattr(emitter._NativeAArch64Emission, "close", close)
        patch.setattr(emitter, "_emit_prepared_aarch64_darwin_lines_active", active)
        with pytest.raises(error_type) as caught:
            emitter._emit_prepared_aarch64_darwin_lines(
                types.SimpleNamespace(functions=[]), native_undefined=[], phase_timing=run.timer,
            )
    assert caught.value is run.error
    assert run.operations[0] == "capture_begin"
    assert run.operations[-3:] == [failure, "sink_close", "capture_end"]
    assert emitter._AARCH64_EMISSION_ACTIVE is False
    assert len(retained) == 1
    sink, carrier = retained[0]
    assert sink.fragments.closed and sink.scratch._closed
    assert not carrier.valid and carrier.owner is None
    emitter.require_direct_instruction_capture_idle()
    rows = _rows("".join(run.sink.lines))
    expected = []
    if enabled:
        for current in PHASES[:PHASES.index(phase) + 1]:
            expected.append((current, "begin"))
            if current != phase:
                expected.append((current, "complete"))
        assert run.timer.totals_ns == [0] * 16
    else:
        assert run.reads == []
    assert [(row["phase"], row["event"]) for row in rows] == expected



def test_worker_prepare_detail_preserves_aggregate_and_original_error(monkeypatch):
    run = _mock_tail(monkeypatch, failure="retire")
    timing.mark_worker_owned_finalize_timing(run.timer)
    with pytest.raises(ValueError) as caught:
        run.invoke()
    assert caught.value is run.error
    rows = _rows("".join(run.sink.lines))
    assert [(row["scope"], row["phase"], row["event"]) for row in rows] == [
        ("backend_finalize", "prepare", "begin"),
        ("aarch64_prepare", "retire_emission", "begin"),
    ]
    assert run.timer.totals_ns == [0] * 16



@pytest.mark.parametrize("fault", (None, "clock", "write", "flush"))
def test_worker_prepare_detail_faults_never_replace_failure_or_mutate_timer(monkeypatch, fault):
    timer = timing.ModulePhaseTiming("fixture")
    timing.mark_worker_owned_finalize_timing(timer)
    sink = Sink(fault)
    monkeypatch.setattr(timing, "sys", types.SimpleNamespace(stderr=sink, implementation=sys.implementation))
    def clock():
        if fault == "clock":
            raise DiagnosticAbort("detail clock")
        return 100
    monkeypatch.setattr(timing.time, "perf_counter_ns", clock)
    original = ValueError("original")
    with pytest.raises(ValueError) as caught:
        try:
            raise original
        finally:
            started = timing.begin_aarch64_prepare_progress(timer, "typed_prepare")
            timing.complete_aarch64_prepare_progress(timer, "typed_prepare", started)
    assert caught.value is original
    assert not timer.failed and timer.totals_ns == [0] * 16


def test_worker_prepare_detail_locates_prevalidation_failure(monkeypatch):
    from pcc.backend.self_backend_aarch64_darwin import AArch64EmissionFragments, _NativeAArch64Emission
    timer = timing.ModulePhaseTiming("fixture")
    timing.mark_worker_owned_finalize_timing(timer)
    logger = Sink()
    monkeypatch.setattr(timing, "sys", types.SimpleNamespace(stderr=logger, implementation=sys.implementation))
    # Actual pre-validation branch, without constructing an unrelated active
    # module or instruction capture. The original exception is still required.
    sink = object.__new__(_NativeAArch64Emission)
    # __init__ always creates the fragment owner; the CPython finish wrapper
    # reads it to commit private module IDs before pre-validation.
    sink.fragments = AArch64EmissionFragments(capture_semantics=False)
    sink.collecting_optimized = False
    sink._peephole_boundary_retirement = None
    sink._span_owner_transfer = None
    with pytest.raises(BackendUnavailable, match="optimized module capture is not active"):
        sink.finish_optimized_instructions(set(), [], phase_timing=timer)
    assert [(row["scope"], row["phase"], row["event"]) for row in _rows("".join(logger.lines))] == [
        ("aarch64_prepare", "typed_prepare", "begin"),
    ]


def test_worker_prepare_detail_rejects_public_timer_and_unknown_phase(monkeypatch):
    logger = Sink()
    monkeypatch.setattr(timing, "sys", types.SimpleNamespace(stderr=logger, implementation=sys.implementation))
    def unexpected_clock():
        pytest.fail("a non-owner or unknown phase may not read the clock")
    monkeypatch.setattr(timing.time, "perf_counter_ns", unexpected_clock)
    ordinary = timing.ModulePhaseTiming("public")
    owned = timing.ModulePhaseTiming("worker")
    timing.mark_worker_owned_finalize_timing(owned)
    class Observer:
        def __getattribute__(self, name):
            raise AssertionError("public observer must remain untouched")
    for timer, phase in ((ordinary, "typed_prepare"), (Observer(), "retire_emission"), (owned, "unknown")):
        assert timing.begin_aarch64_prepare_progress(timer, phase) == 0
        timing.complete_aarch64_prepare_progress(timer, phase, 1)
    assert logger.lines == []


@pytest.mark.parametrize("target", TARGETS)
def test_worker_prepare_detail_real_transport_bytes_and_receipts(monkeypatch, target):
    from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_transport
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.backend.native_object import encode_native_object_from_sections
    source = 'target triple = "' + target + '"\n' + _IR
    sink = Sink()
    monkeypatch.setattr(timing, "sys", types.SimpleNamespace(stderr=sink, implementation=sys.implementation))
    outputs = []
    for owned in (False, True):
        sink.lines.clear()
        timer = timing.ModulePhaseTiming("fixture.worker")
        if owned:
            timing.mark_worker_owned_finalize_timing(timer)
        transport = emit_aarch64_darwin_indexed_transport(parse_self_backend_module(source), phase_timing=timer)
        sections, undefined = transport.assemble_sections()
        outputs.append(encode_native_object_from_sections(sections, undefined=undefined))
        rows = _rows("".join(sink.lines))
        _check_finalization_receipts([row for row in rows if row["scope"] == "backend_finalize"],
                                     linux=target == TARGETS[1], optimize=True, module="fixture.worker")
        details = [row for row in rows if row["scope"] == "aarch64_prepare"]
        assert [(row["phase"], row["event"]) for row in details] == ([
            (phase, event) for phase in ("retire_emission", "metadata_labels", "typed_prepare")
            for event in ("begin", "complete")
        ] if owned else [])
        assert all(row["parent"] == "prepare" and row["module"] == "fixture.worker" for row in details)
    assert outputs[0] == outputs[1]

def test_prepare_receipt_begins_before_existing_sink_validation(monkeypatch):
    run = _mock_tail(monkeypatch)
    run.namespace["structured_counts"] = None
    with pytest.raises(BackendUnavailable, match="native text emission sinks are incomplete"):
        run.invoke()
    assert run.operations == ["retire"]
    assert [(row["phase"], row["event"]) for row in _rows("".join(run.sink.lines))] == [("prepare", "begin")]


_IR = '''define i64 @probe(i64 %value) {
entry:
  %sum = add i64 %value, 7
  ret i64 %sum
}
'''


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("optimize", (False, True))
@pytest.mark.parametrize("tables", (False, True))
@pytest.mark.parametrize("empty", (False, True))
def test_real_transport_timing_preserves_encoded_sections(monkeypatch, target, optimize, tables, empty):
    from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_transport
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.backend.native_object import NativeObjectError, encode_native_object_from_sections

    monkeypatch.setenv("PCC_PRECISE_STACKMAP_TABLES", "1" if tables else "0")
    monkeypatch.delenv("PCC_SELF_TARGET_PASS_TRANSPORT", raising=False)
    source = 'target triple = "' + target + '"\n' + ("" if empty else _IR)
    outcomes = []
    sink = Sink()
    monkeypatch.setattr(timing, "sys", types.SimpleNamespace(stderr=sink, implementation=sys.implementation))
    for enabled in (False, True):
        sink.lines.clear()
        timer = timing.ModulePhaseTiming("fixture.transport") if enabled else None
        transport = emit_aarch64_darwin_indexed_transport(
            parse_self_backend_module(source), optimize=optimize, phase_timing=timer,
        )
        assert transport.native_finalized
        assert transport.fallback_instruction_count == 0
        sections, undefined = transport.assemble_sections()
        if empty:
            # The default local text anchor is a real section. A missing
            # section inventory must still be rejected independently.
            from pcc.backend import macho_obj, macho_spec
            from pcc.backend.native_object import decode_packed_native_object

            assert sections == [macho_obj.Section(
                "__text", "__TEXT", data=b"", align_log2=0,
                flags=macho_spec.S_ATTR_PURE_INSTRUCTIONS,
                symbols=(macho_obj.TextSymbol("ltmp0", 0, external=False),),
            )] and undefined == []
            assert transport.structured_instruction_count == 0
            encoded = encode_native_object_from_sections(sections, undefined=undefined)
            packed = decode_packed_native_object(encoded)
            assert packed.sections[0].data_size == 0
            assert not packed.symbols[0].external and packed.symbols[0].offset == 0
            with pytest.raises(NativeObjectError, match="^at least one section is required$"):
                encode_native_object_from_sections([], undefined=undefined)
            outcomes.append((sections, undefined, encoded))
        else:
            encoded = encode_native_object_from_sections(sections, undefined=undefined)
            assert sections and encoded
            outcomes.append((sections, undefined, encoded))
        rows = _rows("".join(sink.lines))
        if enabled:
            _check_finalization_receipts(rows, linux=target == TARGETS[1],
                                         optimize=optimize, module="fixture.transport")
        else:
            assert rows == []
    assert outcomes[0] == outcomes[1]


PROGRAM = '''from pcc.backend.indexed_phase_timing import ModulePhaseTiming

def main():
    timer = ModulePhaseTiming("fixture.finalize")
    for phase in ("prepare", "layout", "stackmaps", "unwind", "dwarf", "sections"):
        started = timer.begin_backend_finalize(phase)
        timer.complete_backend_finalize(phase, started)
    assert len(timer.totals_ns) == 16
    for value in timer.totals_ns:
        assert value == 0
    assert not timer.failed
    assert timer.begin_backend_finalize("unknown") == 0
    timer.complete_backend_finalize("unknown", 1)
    print("finalize receipts preserve sixteen aggregates")

main()
'''


def _check_program_receipts(stderr):
    rows = _rows(stderr)
    assert [(row["phase"], row["event"]) for row in rows] == [
        (phase, event) for phase in PHASES for event in ("begin", "complete")
    ]
    for row in rows:
        assert row["scope"] == row["parent"] == "backend_finalize"
        assert row["module"] == "fixture.finalize" and row["clock_ok"] == "1"
        assert ("duration_ns" in row) is (row["event"] == "complete")
        if row["event"] == "complete":
            assert int(row["duration_ns"]) >= 0


def test_compiled_receipts_match_same_source_reference(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    source = tmp_path / "finalize_receipts.py"
    source.write_text(PROGRAM, encoding="utf-8")
    environment = dict(os.environ, PYTHONPATH=str(ROOT))
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=20, env=environment)
    assert reference.returncode == 0, reference.stderr
    assert reference.stdout == "finalize receipts preserve sixteen aggregates\n"
    _check_program_receipts(reference.stderr)
    # The native entry's source closure is local; unlike CPython it must not
    # import arbitrary compiler internals from PYTHONPATH at runtime. Admit
    # the exact production module under its real dotted name, not a stub or
    # a rewritten timer, so both compiler routes compile the same owner.
    provider = tmp_path / "pcc" / "backend" / "indexed_phase_timing.py"
    provider.parent.mkdir(parents=True)
    provider.write_bytes((ROOT / "pcc" / "backend" / "indexed_phase_timing.py").read_bytes())
    binary = tmp_path / "finalize_receipts"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    native_environment = dict(environment)
    native_environment.pop("PYTHONPATH", None)
    for backend in (0,):
        ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20,
                             env=dict(native_environment, PCC_GC_BACKEND=str(backend)))
        assert ran.returncode == 0, f"GC{backend}: {ran.stdout}; {ran.stderr}"
        assert ran.stdout == reference.stdout, f"GC{backend}"
        _check_program_receipts(ran.stderr)


@pytest.mark.pcc_gate(platforms=("linux", "darwin"), machines=("aarch64", "arm64"))
def test_native_aarch64_compile_emits_actual_finalization_receipts(
    tmp_path, monkeypatch, capfd, pcc_runtime_archive, python_program_compiler,
):
    monkeypatch.setenv("PCC_PY_FRONTEND_WORKER_TIMING", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_NATIVE_OBJECT", "1")
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "1")
    # Select the production native sink, not an inherited sidecar/text/deferred
    # experiment. Leave resource guards and correctness checks unchanged.
    for name in (
        "PCC_DIRECT_INDEXED_KERNEL_VALIDATE", "PCC_TEXT_INDEXED_KERNEL_EMIT",
        "PCC_DIRECT_INDEXED_SIDECAR", "PCC_INDEXED_HANDOFF_REQUEST",
        "PCC_PY_FRONTEND_IN_PROCESS_CODEGEN", "PCC_HOST_INDEXED_PROCESS_SPLIT",
        "PCC_DEFER_SELF_LINK_PLAN", "PCC_DEFER_FRONTEND_CODEGEN_PLAN",
    ):
        monkeypatch.delenv(name, raising=False)
    source = tmp_path / "finalize_native.py"
    source.write_text("def main():\n    print(6 * 7)\n\nmain()\n", encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=20)
    assert reference.returncode == 0 and reference.stderr == ""
    binary = tmp_path / "finalize_native"
    capfd.readouterr()
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="off")
    captured = capfd.readouterr().err
    saved = Path(str(binary) + ".compile.stderr")
    if saved.exists():
        captured += saved.read_text(encoding="utf-8")
    lines = [line for line in captured.splitlines() if line.startswith("pcc coarse phase scope=backend_finalize ")]
    rows = _rows("\n".join(lines))
    assert rows, "compiler route did not execute instrumented native finalization"
    modules = {}
    for row in rows:
        modules.setdefault(row["module"], []).append(row)
    for module, module_rows in modules.items():
        _check_finalization_receipts(module_rows, linux=sys.platform != "darwin",
                                     optimize=True, module=module)
    detail_lines = [line for line in captured.splitlines() if line.startswith("pcc coarse phase scope=aarch64_prepare ")]
    detail_modules = {}
    for row in _rows("\n".join(detail_lines)):
        detail_modules.setdefault(row["module"], []).append(row)
    assert set(detail_modules) == set(modules), "private worker prepare markers missing"
    for module_rows in detail_modules.values():
        assert [(row["phase"], row["event"]) for row in module_rows] == [
            (phase, event) for phase in ("retire_emission", "metadata_labels", "typed_prepare")
            for event in ("begin", "complete")
        ]
        assert all(row["parent"] == "prepare" and row["clock_ok"] == "1" for row in module_rows)
    for backend in (0,):
        ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20,
                             env=dict(os.environ, PCC_GC_BACKEND=str(backend)))
        assert ran.returncode == 0, f"GC{backend}: {ran.stdout}; {ran.stderr}"
        assert ran.stdout == reference.stdout and ran.stderr == "", f"GC{backend}"
