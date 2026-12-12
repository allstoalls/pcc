"""Bounded worker-owned x64 emit child receipt, no default clock or log."""
import pytest
from pcc.backend import self_backend_x86_64_linux as x86
from pcc.backend.indexed_phase_timing import ModulePhaseTiming, mark_worker_owned_phase_timing

IR = '''target triple = "x86_64-unknown-linux-gnu"

define i64 @first(i64 %value) {
entry:
  %result = add i64 %value, 3
  ret i64 %result
}

define i64 @second(i64 %value) {
entry:
  %result = sub i64 %value, 2
  ret i64 %result
}
'''


def _fields(stderr):
    rows = [line for line in stderr.splitlines() if line.startswith('pcc x86 function emit subphases ')]
    assert len(rows) == 1
    return dict(field.split('=',1) for field in rows[0].split()[5:])


@pytest.mark.parametrize('post', (False, True))
def test_worker_owned_emit_detail_exact_assembly_and_counts(monkeypatch, capsys, post):
    monkeypatch.setenv('PCC_X86_FUNCTION_EMIT_DETAIL','1')
    monkeypatch.delenv('PCC_SELF_X86_TYPED_MIR', raising=False)
    monkeypatch.setattr(x86,'_POST_SELECTION_PASSES',post)
    expected=x86._emit_x86_64_module(IR)
    assert 'pcc x86 function emit subphases' not in capsys.readouterr().err
    timer=ModulePhaseTiming('actual.two_functions')
    mark_worker_owned_phase_timing(timer)
    actual=x86._emit_x86_64_module(IR,phase_timing=timer)
    fields=_fields(capsys.readouterr().err)
    assert actual==expected and len(timer.totals_ns)==16 and not timer.failed
    assert fields['module']=='actual.two_functions' and fields['clock_ok']=='1' and fields['functions']=='2'
    assert fields['typed_mir_direct_success']==fields['typed_mir_compact_success']=='0'
    optional={'typed_mir_direct','typed_mir_compact','post_frame_register','post_jump_thread','post_copy_retarget','post_pointer_retire'}
    for name in x86._X86_FUNCTION_EMIT_DETAIL_NAMES:
        count=int(fields[name+'_count'])
        if name.startswith('typed_mir'): assert count==0
        elif name in optional: assert count==(2 if post else 0)
        else: assert count==2
        assert int(fields[name+'_ns'])>=0
    assert sum(int(fields[name+'_ns'])for name in x86._X86_FUNCTION_EMIT_DETAIL_NAMES)<=timer.totals_ns[6]


def test_default_public_and_custom_emitter_do_not_create_detail(monkeypatch, capsys):
    expected=x86._emit_x86_64_module(IR)
    def forbidden(): pytest.fail('default/public/custom route allocated detail')
    monkeypatch.setattr(x86,'_X86FunctionEmitDetail',forbidden)
    monkeypatch.delenv('PCC_X86_FUNCTION_EMIT_DETAIL',raising=False)
    assert x86._emit_x86_64_module(IR)==expected
    regular=ModulePhaseTiming('regular.worker')
    mark_worker_owned_phase_timing(regular)
    assert x86._emit_x86_64_module(IR,phase_timing=regular)==expected
    monkeypatch.setenv('PCC_X86_FUNCTION_EMIT_DETAIL','1')
    assert x86._emit_x86_64_module(IR)==expected
    public=ModulePhaseTiming('public')
    assert x86._emit_x86_64_module(IR,phase_timing=public)==expected
    owned=ModulePhaseTiming('owned')
    mark_worker_owned_phase_timing(owned)
    original=x86._emit_function
    def custom(func, plan, *, phase_timing=None):
        return original(func,plan,phase_timing=phase_timing)
    monkeypatch.setattr(x86,'_emit_function',custom)
    assert x86._emit_x86_64_module(IR,phase_timing=owned)==expected
    assert 'pcc x86 function emit subphases' not in capsys.readouterr().err


@pytest.mark.parametrize('failure', ('start','end','backward','zero'))
def test_detail_clock_failure_preserves_existing_timer_and_counts(monkeypatch,capsys,failure):
    detail=x86._X86FunctionEmitDetail()
    original_timer=ModulePhaseTiming('unchanged')
    calls=[]
    def clock():
        calls.append(1)
        if failure=='zero': return 0
        if failure=='start' or (failure=='end' and len(calls)==2): raise RuntimeError('clock failed')
        return 100 if len(calls)==1 else 99
    monkeypatch.setattr(x86.time,'perf_counter_ns',clock)
    began=detail.start();detail.finish(0,began)
    detail.finish(13,detail.start());detail.finish(14,detail.start())
    detail.report('failed.clock')
    fields=_fields(capsys.readouterr().err)
    assert fields['clock_ok']=='0' and fields['functions']=='1'
    assert fields['initial_setup_count']==fields['builder_append_count']==fields['kernel_mapping_retire_count']=='1'
    assert not any(key.endswith('_ns') for key in fields)
    assert not original_timer.failed and original_timer.totals_ns==[0]*16


@pytest.mark.parametrize('compact', (False, True))
def test_detail_typed_mir_attempt_counts_and_exact_route(monkeypatch, capsys, compact):
    monkeypatch.setenv('PCC_SELF_X86_TYPED_MIR','1')
    monkeypatch.setenv('PCC_SELF_X86_TYPED_MIR_COMPACT','1' if compact else '0')
    monkeypatch.delenv('PCC_X86_FUNCTION_EMIT_DETAIL',raising=False)
    expected=x86._emit_x86_64_module(IR)
    capsys.readouterr()
    monkeypatch.setenv('PCC_X86_FUNCTION_EMIT_DETAIL','1')
    timer=ModulePhaseTiming('typed.route')
    mark_worker_owned_phase_timing(timer)
    actual=x86._emit_x86_64_module(IR,phase_timing=timer)
    fields=_fields(capsys.readouterr().err)
    assert actual==expected and fields['functions']=='2' and fields['clock_ok']=='1'
    selected='typed_mir_compact' if compact else 'typed_mir_direct'
    other='typed_mir_direct' if compact else 'typed_mir_compact'
    assert fields[selected+'_count']=='2' and fields[selected+'_success']=='2'
    assert fields[other+'_count']==fields[other+'_success']=='0'
    assert fields['initial_setup_count']==('0' if compact else '2')
    assert fields['prologue_count']==fields['instruction_select_emit_count']=='0'
    assert fields['builder_append_count']==fields['kernel_mapping_retire_count']=='2'
    assert sum(int(fields[name+'_ns'])for name in x86._X86_FUNCTION_EMIT_DETAIL_NAMES)<=timer.totals_ns[6]


def test_detail_finalize_only_worker_and_custom_add_denial(monkeypatch,capsys):
    from pcc.backend.indexed_phase_timing import mark_worker_owned_finalize_timing
    monkeypatch.setenv('PCC_X86_FUNCTION_EMIT_DETAIL','1')
    marker=[]
    def report(detail,name): marker.append((name,detail.counts[14]))
    monkeypatch.setattr(x86._X86FunctionEmitDetail,'report',report)
    canonical=ModulePhaseTiming('split.backend')
    mark_worker_owned_finalize_timing(canonical)
    custom=ModulePhaseTiming('custom.add')
    mark_worker_owned_finalize_timing(custom)
    original=custom.add
    custom.add=lambda phase,start: original(phase,start)
    # The split backend's stable observer is anchored to real stderr.
    with capsys.disabled():
        expected=x86._emit_x86_64_module(IR,phase_timing=canonical)
        assert x86._emit_x86_64_module(IR,phase_timing=custom)==expected
    assert marker==[('split.backend',2)]


def _census_fields(stderr):
    rows = [line for line in stderr.splitlines() if line.startswith("pcc x86 function line census ")]
    assert len(rows) == 1
    return dict(field.split("=", 1) for field in rows[0].split()[5:])


@pytest.mark.parametrize("post", (False, True))
def test_worker_line_census_preserves_exact_assembly_and_pass_inventory(monkeypatch, capsys, post):
    monkeypatch.setenv("PCC_X86_FUNCTION_EMIT_DETAIL", "1")
    monkeypatch.setenv("PCC_X86_FUNCTION_LINE_CENSUS", "1")
    monkeypatch.delenv("PCC_SELF_X86_TYPED_MIR", raising=False)
    monkeypatch.setattr(x86, "_POST_SELECTION_PASSES", post)
    expected = x86._emit_x86_64_module(IR)
    assert "pcc x86 function line census" not in capsys.readouterr().err
    timer = ModulePhaseTiming("canonical.census")
    mark_worker_owned_phase_timing(timer)
    actual = x86._emit_x86_64_module(IR, phase_timing=timer)
    fields = _census_fields(capsys.readouterr().err)
    assert actual == expected and fields["module"] == "canonical.census"
    assert fields["complete"] == "1" and fields["timing_perturbed"] == "1"
    previous_output = None
    for index, name in enumerate(x86._X86_LINE_CENSUS_NAMES):
        calls = int(fields[name + "_calls"])
        assert calls == (2 if post or index < 2 else 0)
        old, new = int(fields[name + "_input_rows"]), int(fields[name + "_output_rows"])
        removed, introduced = int(fields[name + "_retired_rows"]), int(fields[name + "_introduced_rows"])
        assert old - removed + introduced == new
        assert 0 <= int(fields[name + "_changed_calls"]) <= calls
        assert 0 <= int(fields[name + "_input_frame_rows"]) <= int(fields[name + "_input_instruction_rows"]) <= old
        if previous_output is not None and calls:
            assert old == previous_output
        previous_output = new
    assert int(fields["frame_owner_scan_calls"]) <= int(fields["frame_register_calls"])
    assert int(fields["frame_owner_scan_rows"]) <= int(fields["frame_register_input_rows"])
    assert int(fields["frame_owner_cfg_builds"]) <= int(fields["frame_owner_scan_calls"])
    assert int(fields["frame_owner_solve_calls"]) <= int(fields["frame_owner_cfg_builds"])
    assert int(fields["copy_owner_cfg_builds"]) <= int(fields["copy_retarget_calls"])
    assert int(fields["copy_owner_scratch_retargeted"]) <= int(fields["copy_owner_scratch_lookahead_calls"])
    # Text output is not a direct builder submission.
    assert fields["builder_calls"] == fields["builder_rows"] == "0"


def test_line_census_streaming_builder_has_exact_same_sections_and_raw_row_counts(monkeypatch, capsys):
    from pcc.backend.x86_64_asm_driver import X86ModuleBuilder, assemble_builder
    monkeypatch.delenv("PCC_SELF_X86_TYPED_MIR", raising=False)
    monkeypatch.setenv("PCC_X86_FUNCTION_EMIT_DETAIL", "1")
    monkeypatch.setenv("PCC_X86_FUNCTION_LINE_CENSUS", "1")

    def run(timer):
        builder = X86ModuleBuilder()
        plans = []
        x86._emit_x86_64_module(IR, builder=builder, stack_map_plans_out=plans, phase_timing=timer)
        from pcc.backend.elf_x86_64 import emit_relocatable
        return emit_relocatable(assemble_builder(
            builder, (), plans, function_symbol=x86._asm_symbol,
            block_label=x86._block_label, consume_stack_map_plans=True,
        ))

    reference = run(None)
    assert "pcc x86 function line census" not in capsys.readouterr().err
    timer = ModulePhaseTiming("canonical.builder")
    mark_worker_owned_phase_timing(timer)
    actual = run(timer)
    fields = _census_fields(capsys.readouterr().err)
    assert actual == reference and fields["complete"] == "1"
    assert int(fields["builder_calls"]) == 2
    counts = sum(int(fields["builder_" + kind + "_rows"]) for kind in ("instruction", "label", "directive", "blank"))
    assert counts == int(fields["builder_rows"]) > 0
    assert int(fields["builder_instruction_rows"]) > 0


def test_line_census_exact_multiplicity_not_rewrite_alignment(capsys):
    census = x86._X86FunctionLineCensus()
    old = ["  mov r10, r11", "  mov r10, r11", ".Lkeep:", "  ret"]
    snapshot = census.snapshot(old)
    old[1] = "  mov r10, r12"
    old.pop()
    old.append("  ret")
    old.append("  ret")
    census.record(0, snapshot, old)
    # An exact reorder is a changed call even if its multiset deltas are zero.
    census.record(1, ["a", "b"], ["b", "a"])
    census.record(2, [".L0:", "  ret"], [".L0:", "  ret"])
    census.builder_input([".L0:", "", "  .size f, .-f", "  ret"])
    census.report("unit")
    fields = _census_fields(capsys.readouterr().err)
    assert fields["forward_frame_changed_calls"] == "1"
    assert fields["forward_frame_retired_rows"] == "1"
    assert fields["forward_frame_introduced_rows"] == "2"
    assert fields["fuse_compare_changed_calls"] == "1"
    assert fields["fuse_compare_retired_rows"] == fields["fuse_compare_introduced_rows"] == "0"
    assert fields["frame_register_changed_calls"] == "0"
    assert fields["builder_rows"] == "4"


def test_line_census_limit_fails_closed_without_mutating_input(monkeypatch, capsys):
    census = x86._X86FunctionLineCensus()
    monkeypatch.setattr(x86, "_X86_LINE_CENSUS_MAX_ROWS", 1)
    rows = ["a", "b"]
    assert census.snapshot(rows) is None and rows == ["a", "b"]
    census.report("bounded")
    fields = _census_fields(capsys.readouterr().err)
    assert fields == {"module": "bounded", "complete": "0", "timing_perturbed": "1"}


def test_line_census_disabled_on_default_and_unowned_observer(monkeypatch, capsys):
    monkeypatch.setenv("PCC_X86_FUNCTION_LINE_CENSUS", "1")
    monkeypatch.delenv("PCC_X86_FUNCTION_EMIT_DETAIL", raising=False)
    monkeypatch.delenv("PCC_SELF_X86_TYPED_MIR", raising=False)
    def forbidden():
        pytest.fail("default route allocated a canonical line census")
    monkeypatch.setattr(x86, "_X86FunctionLineCensus", forbidden)
    expected = x86._emit_x86_64_module(IR)
    owned = ModulePhaseTiming("owned.no-detail")
    mark_worker_owned_phase_timing(owned)
    assert x86._emit_x86_64_module(IR, phase_timing=owned) == expected
    monkeypatch.setenv("PCC_X86_FUNCTION_EMIT_DETAIL", "1")
    assert x86._emit_x86_64_module(IR, phase_timing=ModulePhaseTiming("unowned")) == expected
    assert "pcc x86 function line census" not in capsys.readouterr().err


def test_actual_scratch_lookahead_counts_terminal_and_eof_rows_without_changing_proof():
    from pcc.backend import x86_64_register_copies as copies
    observed = [0] * 8
    mask = 1 << copies._REG_BASE["r10"]
    cases = [
        ([".Lboundary:"], False, 1),
        (["  .cfi_remember_state", "  ret"], True, 2),
        (["  .cfi_remember_state"], False, 1),
        ([], False, 0),
        (["  jmp .Lboundary"], False, 1),
    ]
    for rows, result, _visits in cases:
        assert copies._scratch_dead_from(rows, 0, mask) is result
        assert copies._scratch_dead_from(rows, 0, mask, observed) is result
    assert observed[:2] == [len(cases), sum(case[2] for case in cases)]


def test_actual_copy_liveness_counts_same_single_block_proof():
    from pcc.backend import x86_64_register_copies as copies
    observed = [0] * 8
    args = (3, [0, 0, 0], [0, 0, 0], [0, 0, 0], {}, [2], [""], [0])
    expected = copies._dead_moves(*args)
    assert copies._dead_moves(*args, observed) == expected
    # 1 real CFG call, 1 block, 1 visit of 3 row coordinates, 3 final rows.
    assert observed[2:7] == [1, 1, 1, 3, 3]


def test_actual_frame_liveness_counts_requeues_without_changing_solution():
    from pcc.backend import x86_64_frame_registers as frame
    successors = [[1], [0]]
    uses, kills = [1, 2], [0, 0]
    expected_in, expected_out = [0, 0], [0, 0]
    frame._solve_frame_liveness(successors, uses, kills, expected_in, expected_out)
    observed = [0] * 9
    actual_in, actual_out = [0, 0], [0, 0]
    frame._solve_frame_liveness(successors, uses, kills, actual_in, actual_out, observed)
    assert actual_in == expected_in == [3, 3]
    assert actual_out == expected_out == [3, 3]
    assert observed[4:6] == [1, 2] and observed[6] > 0
