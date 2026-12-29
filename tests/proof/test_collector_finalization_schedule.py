"""Source-bound phase bridge: actual cut orchestration, not a whole GC proof."""
from pathlib import Path
import ast
import re
from itertools import product

import pytest

from pcc.proof import extract, extract_collector_finalization_schedule as projection
from pcc.proof import collector_finalization_schedule_source as source
from pcc.proof import collector_finalization_events as events
from pcc.proof.certificate import certificate_lines
from pcc.proof.recheck import recheck
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(projection.__file__).parent


def test_current_schedule_and_cut_source():
    assert (PROOF / "collector_finalization_schedule_source.py").read_text() == projection.translate()
    # The event macro interfaces are exactly the same cut that the existing
    # loop-specific proofs consume. Not a new model of the loop internals.
    assert (PROOF / "collector_disposal_source.py").read_text() == extract.translate_disposal()


def test_finalization_schedule_theorems():
    path = str(PROOF / "collector_finalization_schedule.py")
    session = Session()
    session.check_file(path)
    recheck(certificate_lines(session.kernel))
    confirm_natively(path)


def changed(tmp_path, old, new):
    text = projection.SOURCE.read_text()
    # Choose the actual top-level orchestration, not the separately bound
    # per-record retry helper which now also releases these leases.
    prefix, body = text.split('@c_abi_export("pcc_gc_backend0_collect_impl")', 1)
    # A deeper raw-value branch now has its own capture; a mutation
    # starting with explicit indentation must target the exact source row.
    pattern = r"^" + re.escape(old) if old.startswith(" ") else re.escape(old)
    matches = list(re.finditer(pattern, body, re.MULTILINE))
    if matches:
        assert len(matches) == 1, old
        start,end = matches[0].span()
        body = body[:start]+new+body[end:]
    else:
        assert prefix.count(old) == 1, old
        prefix = prefix.replace(old, new)
    path = tmp_path / projection.SOURCE.name
    path.write_text(prefix+'@c_abi_export("pcc_gc_backend0_collect_impl")'+body)
    return path


@pytest.mark.parametrize("old,new", (
    # The projection accepts these malformed control sequences; the
    # checked source branch/safety theorem, not just an AST hash, fails.
    ("        if weak_callbacks > 0:\n            py_weakref_run_queued_callbacks(pending_cell, 1)\n        _maybe_finalize_unreachable(callback_holds, count)",
     "        _maybe_finalize_unreachable(callback_holds, count)\n        if weak_callbacks > 0:\n            py_weakref_run_queued_callbacks(pending_cell, 1)"),
    ("        pcc_thread_world_reacquire_held(depth)",
     "        pcc_thread_world_reacquire_held(0)"),
    ("        pcc_thread_world_reacquire_held(depth)\n        collection_stw_start = pcc_platform_monotonic_us()\n        pcc_gc_default_table_reacquire_held(table_depth)",
     "        pcc_gc_default_table_reacquire_held(table_depth)\n        pcc_thread_world_reacquire_held(depth)\n        collection_stw_start = pcc_platform_monotonic_us()"),
    ("    if weak_callbacks != 0 or finalized != 0:\n        _recheck_batch(unreachable, count)",
     "    if weak_callbacks != 0:\n        _recheck_batch(unreachable, count)"),
    ("        if weak_callbacks > 0:\n            py_weakref_run_queued_callbacks(pending_cell, 1)",
     "        if weak_callbacks > 1:\n            py_weakref_run_queued_callbacks(pending_cell, 1)"),
    ("    if weak_callbacks > 0 or user_code != 0:",
     "    if weak_callbacks > 0 and user_code != 0:"),
    ("    store_ptr(pending_cell, 8, null())",
     "    store_ptr(pending_cell, 16, null())"),
))
def test_changed_schedule_cannot_inhabit_source_theorem(tmp_path, old, new):
    translated = projection.translate(changed(tmp_path, old, new))
    assert translated != projection.translate()
    session = Session()
    session._check_source("<changed schedule>", "pcc.proof.collector_finalization_schedule_source", translated)
    with pytest.raises(CheckError) as rejected:
        session.load("pcc.proof.collector_finalization_schedule")
    assert Path(rejected.value.path).name == "collector_finalization_schedule.py"


def test_late_clear_before_recheck_has_no_proof(tmp_path):
    text = projection.SOURCE.read_text()
    old = "    py_weakref_clear_gc0_candidates()"
    before = "    if weak_callbacks != 0 or finalized != 0:"
    assert text.count(old) == text.count(before) == 1
    path = tmp_path / projection.SOURCE.name
    path.write_text(text.replace(old, "").replace(before, old + "\n" + before))
    translated = projection.translate(path)
    assert translated != projection.translate()
    session = Session()
    session._check_source("<early late-clear>", "pcc.proof.collector_finalization_schedule_source", translated)
    with pytest.raises(CheckError) as rejected:
        session.load("pcc.proof.collector_finalization_schedule")
    assert Path(rejected.value.path).name == "collector_finalization_schedule.py"


@pytest.mark.parametrize("old,new,message", (
    ("        table_depth: i64 = pcc_gc_default_table_release_held()\n", "", "missing or repeated critical"),
    ("pcc_gc_default_table_reacquire_held(table_depth)", "pcc_gc_default_table_reacquire_held(1)", "table depth token"),
    ("        _maybe_finalize_unreachable(callback_holds, count)\n", "", "missing or repeated critical"),
    ("        _recheck_batch(unreachable, count)\n", "", "missing or repeated critical"),
    ("        callback_holds = _capture_callback_holds(unreachable, count)\n", "", "missing or repeated critical"),
    ("        _revalidate_callback_holds(callback_holds, unreachable, count)\n", "", "missing or repeated critical"),
    ("    py_weakref_clear_gc0_candidates()\n", "", "missing or repeated critical"),
    ("    py_weakref_clear_gc0_candidates()\n", "    pcc_gc_note_object_freeing(obj)\n    py_weakref_clear_gc0_candidates()\n", "unsupported collector effect"),
    ('"pcc_thread_world_reacquire_held", (c_int64,), c_void', '"different_world_reacquire", (c_int64,), c_void', "ABI binding"),
    ("py_weakref_run_queued_callbacks(pending_cell, 1)", "py_weakref_run_queued_callbacks(pending_cell, 0)", "phase call arguments"),
    ("        _maybe_finalize_unreachable(callback_holds, count)\n",
     "        _maybe_finalize_unreachable = py_user_del_dispatch\n        _maybe_finalize_unreachable(callback_holds, count)\n", "shadowed phase operation"),
))
def test_unknown_or_missing_effect_is_not_interpreted(tmp_path, old, new, message):
    with pytest.raises(ValueError, match=message):
        projection.translate(changed(tmp_path, old, new))


def test_referent_clear_before_late_weak_clear_is_rejected(tmp_path):
    tree = ast.parse(projection.SOURCE.read_text())
    whole = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_collect")
    late = next(i for i, s in enumerate(whole.body) if ast.unparse(s) == "py_weakref_clear_gc0_candidates()")
    assert ast.unparse(whole.body[late + 1]) == "i: i64 = 0"
    assert isinstance(whole.body[late + 2], ast.While)
    item = whole.body.pop(late)
    whole.body.insert(late + 2, item)
    path = tmp_path / projection.SOURCE.name
    path.write_text(ast.unparse(tree))
    with pytest.raises(ValueError, match="effect escaped hold/clear segment"):
        projection.translate(path)


def run_actual_cut(weak, pending, depth):
    """Execute the *actual cut source segment*, not a hand-coded decision
    table. Existing separately proved loops and external deeds receive
    instrumented phase contracts. This is a differential of orchestration,
    not actual GC behavior or callback implementation.
    """
    body, _ = projection.segment(projection.SOURCE)
    found = []
    batch = object()
    records = object()
    queue = object()
    deferred = object()
    count = 3

    def put(event):
        found.append(event)

    def hold(n, ptr):
        assert n == count and ptr is batch
        put(events.HoldBatch(int(pending)))
        return int(pending)

    def alloc(size):
        put(events.PendingAllocate(size))
        return queue

    def store(ptr, off, value):
        assert ptr is queue and value is None
        put(events.PendingNull(off))

    def enqueue(ptr, items, n):
        assert ptr is queue and items is batch and n == count
        put(events.QueueWeak(weak))
        return weak

    def capture(ptr, n):
        assert ptr is batch and n == count
        put(events.CaptureHolds())
        return records

    def validate(ptr, selected, n):
        assert ptr is records and selected is batch and n == count
        put(events.ValidateHolds())

    def finalize(ptr, n):
        assert ptr is records and n == count
        put(events.FinalizeBatch())

    def release():
        put(events.ReleaseWorld(depth))
        return depth

    def weak_callbacks(ptr, mode):
        assert ptr is queue and mode == 1
        put(events.RunWeak())

    def phase(ptr, n, constructor):
        assert ptr is batch and n == count
        put(constructor())

    def loop(n, ptr, constructor):
        phase(ptr, n, constructor)

    def settle(ptr, selected, n, drop_scope):
        assert ptr is records and selected is batch and n == count and drop_scope is deferred
        put(events.SettleLate())

    scope = {
        "deferred_drops": deferred,
        "unreachable": batch, "count": count, "i64": int,
        "collect_hold": hold, "stack_alloc": alloc, "store_ptr": store, "null": lambda: None,
        "py_weakref_queue_gc0_batch": enqueue,
        "_capture_callback_holds": capture,
        "pcc_gc_default_table_release_held": lambda: (put(events.UnlockTable()), 3)[1],
        "pcc_thread_world_release_held": release,
        "py_weakref_run_queued_callbacks": weak_callbacks,
        "_maybe_finalize_unreachable": finalize,
        "pcc_thread_world_reacquire_held": lambda token: put(events.ReacquireWorld(token)),
        "pcc_gc_default_table_reacquire_held": lambda token: put(events.LockTable()) if token == 3 else pytest.fail("wrong table depth"),
        "_revalidate_callback_holds": validate,
        "_recheck_batch": lambda ptr, n: phase(ptr, n, events.RecheckBatch),
        "_settle_late_finalizers": settle,
        "collect_rearm": lambda n, ptr: loop(n, ptr, events.RearmBatch),
        "_prepare_memoryview_exports": lambda ptr, n: phase(ptr, n, events.PrepareMemoryviewExports),
        "py_weakref_clear_gc0_candidates": lambda: put(events.ClearLateWeak()),
        "collect_clear": lambda n, ptr: loop(n, ptr, events.ClearReferents),
    }
    fn = ast.parse("def execute(): pass").body[0]
    fn.body = body
    exec(compile(ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[])),
                 str(projection.SOURCE), "exec"), scope)
    scope["execute"]()
    return found


def list_of(schedule):
    items = []
    while isinstance(schedule, events.Step):
        items.append(schedule.event)
        schedule = schedule.rest
    assert isinstance(schedule, events.End)
    return items


def test_actual_cut_matches_generated_schedule():
    seen = 0
    for weak, user, depth in product((0, 1, 2, 7, 2147483647, 9223372036854775807),
                                    (False, True), (0, 1, 3, -7, 9223372036854775807)):
        actual = run_actual_cut(weak, user, depth)
        extracted = source.schedule(weak, user, depth)
        assert list_of(extracted) == actual
        assert events.accepted(extracted, events.Begin())
        seen += 1
    assert seen == 60
