"""The actual Ready/clear/free/append/retired-node/owner-drain ordering."""
from pathlib import Path
import ast
import subprocess
import sys
import pytest
from pcc.proof import extract_private_tail_cost as extract
from pcc.proof.extract_primary_side_index import function

PROOF = Path(extract.__file__).parent
COLLECTOR = 'freestanding_gc_cycle_collector.py'


def test_actual_preappend_node_drain_source():
    assert extract.translate() == (PROOF/'private_tail_cost_source.py').read_text()
    source = ast.unparse(function(ast.parse((Path(extract.ROOT)/COLLECTOR).read_text()),'_collect'))
    opened = source.index('_open_deferred_drops(deferred_drops)')
    appended = source.index('survivor_count = _append_dropped_holds(')
    resumed = source.index('pcc_resume_world()', appended)
    node_free = source.index('free(load_ptr(unreachable, i * 8))', resumed)
    desk_free = source.index('free(unreachable)', node_free)
    fifo = source.index('_drain_deferred_drops(deferred_drops)', desk_free)
    survivor = source.index('_release_survivor(load_ptr(survivors, i * 8), cext_marks, i)', fifo)
    assert opened < appended < resumed < node_free < desk_free < fifo < survivor
    # The all-depth handoff is conditional on exactly the source survivor
    # count or actual pending head, after the private node desk is gone.
    read=source.index('pending_drops: i64 = 0 if ptr_is_null(load_ptr(deferred_drops, 0)) != 0 else 1',desk_free)
    release=source.index('pcc_thread_world_release_held()',read)
    restored=source.index('pcc_thread_world_reacquire_held(tail_world_depth)',survivor)
    assert desk_free<read<release<fifo<survivor<restored
    mark_read=source.index('cext_marks = load_ptr(cext_pending, 0)',fifo)
    assert fifo<mark_read<survivor
    route=ast.unparse(function(ast.parse((Path(extract.ROOT)/COLLECTOR).read_text()),'_release_survivor'))
    assert 'if ptr_is_null(marks) == 0 and load_i8(marks, index) != 0:' in route
    assert 'return pcc_thread_gc_release_hold(obj)' in route
    assert 'pcc_capi_cext_release_hold(obj)' in route
    assert route.endswith('py_decref(obj)\n    return 0')


def test_actual_queue_before_ready_cannot_be_counted_again():
    tree=ast.parse((Path(extract.ROOT)/COLLECTOR).read_text())
    collect=ast.unparse(function(tree,'_collect'))
    # Queue is open before late/weak callback settlement and can already
    # contain real owners when the stopped recheck/Ready verdict is read.
    opening=collect.index('_open_deferred_drops(deferred_drops)')
    later=collect.index('_settle_late_finalizers(',opening)
    assert opening<later
    transfer=ast.unparse(function(tree,'pcc_gc_defer_last_drop'))
    assert 'load_i64(o, 0) != 1' in transfer
    assert 'store_ptr(cell, 8, o)' in transfer
    # Count=1 was not decremented when it became a FIFO row, so the
    # physical Ready count already includes it. If nothing is subsequently
    # enqueued, the correct overlay is zero. Adding all FIFO rows yields 2.
    # The universal strict inequality is checked in early_overlay_overcounts.
    physical_ready_count=1
    old_fifo_credit=1
    new_fifo_credit=0
    corrected=physical_ready_count+new_fifo_credit
    wrong=physical_ready_count+old_fifo_credit+new_fifo_credit
    assert corrected==1 and wrong>corrected


def test_source_rejects_node_free_moved_before_append(tmp_path):
    for source in Path(extract.ROOT).glob('*.py'):
        target=tmp_path/source.name
        if source.name!=COLLECTOR:
            target.symlink_to(source.resolve())
            continue
        text=source.read_text()
        append='    survivor_count = _append_dropped_holds(callback_holds, count, survivors, survivor_count)'
        assert text.count(append)==1
        text=text.replace(append,'')
        boundary='    free(unreachable)\n    # Dropping a survivor'
        assert text.count(boundary)==1
        text=text.replace(boundary,'    free(unreachable)\n'+append+'\n    # Dropping a survivor')
        target.write_text(text)
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


def test_source_rejects_last_owner_decrement_on_append(tmp_path):
    # If the early FIFO transfer had consumed the physical header count,
    # the late-only versus whole-queue overlay argument would not hold.
    from pcc.proof import extract_deferred_drop_scope as deferred
    for source in Path(extract.ROOT).glob('*.py'):
        target=tmp_path/source.name
        if source.name!=COLLECTOR:
            target.symlink_to(source.resolve())
            continue
        text=source.read_text()
        old="    store_ptr(cell, 8, o)\n    tail = load_ptr(pending, 8)"
        assert text.count(old)==1
        target.write_text(text.replace(old,
            "    store_ptr(cell, 8, o)\n    store_i64(o, 0, 0)\n    tail = load_ptr(pending, 8)"))
    with pytest.raises(ValueError,match="unsupported deferred drop source: pcc_gc_defer_last_drop"):
        deferred.translate(tmp_path)


def test_tail_induction_starts_from_source_events_not_next_invariants():
    # The finite history records provide actual debit/callback/raw free
    # admission fields, not an unrelated next cut. The proof recursively
    # invokes the one-step refinement from its own preceding observation.
    cases=[
        ('gc_postappend_before_drain.py',('PreludeNode','PreludePoll'),('free_node','poll_nodes')),
        ('gc_source_tail_induction.py',('FIFOStep','SurvivorsStep'),('fifo_cut','fifo_callback_free','survivor_cut','survivor_callback')),
    ]
    for filename,records,steps in cases:
        tree=ast.parse((PROOF/filename).read_text())
        for node in tree.body:
            if isinstance(node,ast.ClassDef) and node.name in records:
                fields=[field.target.id for field in node.body if isinstance(field,ast.AnnAssign) and isinstance(field.target,ast.Name)]
                assert 'next' not in fields and 'pending' not in fields and 'step' not in fields
                if node.name == 'FIFOStep':
                    # These separations now follow from its exact current
                    # physical queue and the framed callback observations.
                    assert not {'debit_apart','distinct','counted_apart','cell_apart','object_apart'}.intersection(fields)
        calls={node.func.id for node in ast.walk(tree) if isinstance(node,ast.Call) and isinstance(node.func,ast.Name)}
        assert set(steps)<=calls
        if filename == 'gc_source_tail_induction.py':
            assert {'fifo_debit_apart','actual_head_distinct','callback_raw_apart'}<=calls


def test_independent_ready_to_physical_tail(tmp_path):
    cert=tmp_path/'ready-to-tail.cert'
    paths=[str(PROOF/name) for name in ('gc_disposal_before_append.py','gc_ready_initial_fifo.py','gc_postappend_before_drain.py',
        'gc_deferred_fifo_detach_observed.py','gc_pending_pair_transport.py','gc_source_tail_induction.py')]
    for command in ([sys.executable,'-m','pcc.proof','export',str(cert),*paths],
                    [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(command,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
