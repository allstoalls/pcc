"""Read who may start a collection from the runtime's collector.

``python -m pcc.proof.extract_collection_entry`` reads ``_collect`` of
``freestanding_gc_cycle_collector.py`` and prints
``pcc/proof/collection_entry_source.py``: what a thread that has just stopped
the world does with the word ``py_gc_collecting``, and whether the word is
written where the moves of ``collection_entry.py`` say. A test repeats this.

This translator is trusted. It knows the word by its name or by the one local
name that holds its address, a stop by the runtime's routine for it, and the
finalizers' time by the pair that gives the world back and takes it again.
"""
from __future__ import annotations

import ast
import os
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
SOURCE = "freestanding_gc_cycle_collector.py"
WORD = "py_gc_collecting"
SLOT = f"collecting_slot = global_addr('{WORD}')"
READ = "atomic_load_i32(collecting_slot, 0, 'acquire') != 0"
STOPPED = [
    "stw: i64 = pcc_stop_the_world()",
    "while stw != 0:\n    pcc_thread_safepoint()\n    stw = pcc_stop_the_world()",
]
GIVES_WAY = f"if {READ}:\n    pcc_resume_world()\n    return 0"
BEGINS = "atomic_store_i32(collecting_slot, 0, 1, 'release')"
ENDS = "atomic_store_i32(collecting_slot, 0, 0, 'release')"
RESUME = "pcc_resume_world()"
TIME = "collection_stw_start: i64 = pcc_platform_monotonic_us()"
OPENS = "depth: i64 = pcc_thread_world_release_held()"
CLOSES = "pcc_thread_world_reacquire_held(depth)"
PAUSE_END = "pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())"
PAUSE_RESTART = "collection_stw_start = pcc_platform_monotonic_us()"
LATE_CALL = "_settle_late_finalizers(callback_holds, unreachable, count, deferred_drops, collection_stw_start, 0)"
LATE_RAW_CALL = "_settle_late_finalizers(callback_holds, unreachable, count, deferred_drops, collection_stw_start, 1)"
RAW_CALL = "_settle_value_only_clear(callback_holds, unreachable, count, deferred_drops, collection_stw_start)"
MANAGED_CALL = "_settle_managed_buffers(callback_holds, unreachable, count, deferred_drops, collection_stw_start)"


def plain(statement):
    return ast.unparse(statement)


# The two short exits and the successful exit all clear ownership while
# stopped and only then resume. The only other window is the finalizer block.
FINISH = [
    "_finish_subset()", ENDS,
    "pcc_gc_tracked_dematerialize(materialization_owned)",
    "pcc_gc_default_table_unlock()",
    "pcc_gc_record_collection_stw_pause(collection_stw_start, pcc_platform_monotonic_us())",
    RESUME,
]
SUCCESS_FINISH = FINISH[:3] + ["_close_deferred_drops(deferred_drops)"] + FINISH[3:]
FINALIZERS = [
    "callback_holds = _capture_callback_holds(unreachable, count)",
    "_close_deferred_drops(deferred_drops)",
    "table_depth: i64 = pcc_gc_default_table_release_held()", PAUSE_END, OPENS,
    "if weak_callbacks > 0:\n    py_weakref_run_queued_callbacks(pending_cell, 1)",
    "_maybe_finalize_unreachable(callback_holds, count)", CLOSES, PAUSE_RESTART,
    "pcc_gc_default_table_reacquire_held(table_depth)", "_open_deferred_drops(deferred_drops)", "_revalidate_callback_holds(callback_holds, unreachable, count)",
    "finalized = 1",
]
TAIL_OPEN = [
    "tail_table_depth: i64 = 0", "tail_world_depth: i64 = 0",
    "pending_drops: i64 = 0 if ptr_is_null(load_ptr(deferred_drops, 0)) != 0 else 1",
    "if survivor_count > 0 or pending_drops != 0:\n    tail_table_depth = pcc_gc_default_table_release_held()\n    tail_world_depth = pcc_thread_world_release_held()",
]
TAIL_CLOSE = "if survivor_count > 0 or pending_drops != 0:\n    pcc_thread_world_reacquire_held(tail_world_depth)\n    pcc_gc_default_table_reacquire_held(tail_table_depth)"
PRIVATE_TAIL = TAIL_OPEN + [
    "_drain_deferred_drops(deferred_drops)", "cext_marks = load_ptr(cext_pending, 0)", "i = 0",
    "while i < survivor_count:\n    collected = collected + _release_survivor(load_ptr(survivors, i * 8), cext_marks, i)\n    i = i + 1",
    "if ptr_is_null(cext_marks) == 0:\n    free(cext_marks)", "free(survivors)", TAIL_CLOSE, "return collected",
]
PROTOCOL_NAMES = {
    "collecting_slot", "pcc_resume_world", "pcc_stop_the_world",
    "pcc_thread_world_release_held", "pcc_thread_world_reacquire_held",
    "pcc_gc_default_table_release_held", "pcc_gc_default_table_reacquire_held",
}


def touches_protocol(statement):
    """Include returns, nested calls and taking an alias of a protected name."""
    return any(isinstance(node, ast.Return) or isinstance(node, ast.Name) and node.id in PROTOCOL_NAMES
               for node in ast.walk(statement))


def collection_paths(body):
    """Check the exits after the initial store and the single optional handoff."""
    if not body or plain(body[-1]) != "return collected":
        return False, False
    finished = False
    windows = 0
    exits_valid = True
    position = 0
    tail_checked = False
    while position < len(body) - 1:
        statement = body[position]
        if not finished and plain(statement) == FINISH[0]:
            if [plain(s) for s in body[position:position + len(SUCCESS_FINISH)]] != SUCCESS_FINISH:
                exits_valid = False
            else:
                finished = True
                position += len(SUCCESS_FINISH)
                continue
        if not finished and isinstance(statement, ast.If) and not statement.orelse and not touches_protocol(statement.test):
            steps = [plain(s) for s in statement.body]
            if steps == FINALIZERS:
                windows += 1
                position += 1
                continue
            if steps == FINISH + ["return 0"]:
                position += 1
                continue
        if finished and plain(statement) == TAIL_OPEN[0]:
            tail_checked = [plain(s) for s in body[position:]] == PRIVATE_TAIL
            if not tail_checked:
                exits_valid = False
            break
        if touches_protocol(statement):
            exits_valid = False
        position += 1
    return finished and exits_valid and tail_checked, windows == 1


def only_known_addresses(trees, binding):
    """Account for every literal reference, including in the collector file.

    Only the binding in _collect may keep the address. Everywhere else the
    address must be consumed by a read, or the name must declare the word.
    """
    definition = f"define_global_i32('{WORD}', 0)"
    state = trees.get("freestanding_gc_state.py")
    if state is None or sum(plain(s) == definition for s in state.body) != 1:
        return False
    if binding is None or plain(binding) != SLOT:
        return False
    allowed = {binding.value.args[0]}
    allowed.update(s.value.args[0] for s in state.body if plain(s) == definition)
    for tree in trees.values():
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "atomic_load_i32"
                    and node.args and isinstance(node.args[0], ast.Call)
                    and plain(node) == f"atomic_load_i32(global_addr('{WORD}'), 0, 'acquire')"):
                allowed.add(node.args[0].args[0])
            if isinstance(node, ast.Constant) and node.value == WORD and node not in allowed:
                return False
    return True


LATE_HANDOFF = [
    "record = ptr_add(records, index * _CALLBACK_RECORD_BYTES)",
    "_close_deferred_drops(deferred_drops)",
    "table_depth: i64 = pcc_gc_default_table_release_held()",
    PAUSE_END, OPENS,
    "_maybe_finalize_unreachable(record, 1)",
    CLOSES, PAUSE_RESTART,
    "pcc_gc_default_table_reacquire_held(table_depth)",
    "_open_deferred_drops(deferred_drops)",
    "_revalidate_callback_holds(records, unreachable, count)",
    "_recheck_batch_mode(unreachable, count, value_mode)",
    "attempts = attempts + 1",
    "index = _pending_finalizer_index(unreachable, count, 0)",
]


def late_handoff_valid(tree, collect):
    helper = next((node for node in tree.body if isinstance(node, ast.FunctionDef)
                   and node.name == "_settle_late_finalizers"), None)
    if helper is None:
        return False
    loops = [s for s in helper.body if isinstance(s, ast.While)]
    if len(loops) != 2 or plain(loops[0].test) != "index < count and attempts < count":
        return False
    if [plain(s) for s in loops[0].body] != LATE_HANDOFF:
        return False
    if plain(helper.body[-1]) != "return collection_stw_start":
        return False
    if any(touches_protocol(s) for s in helper.body[:-1] if s is not loops[0]):
        return False
    expected = LATE_CALL
    calls = [n for n in ast.walk(collect) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "_settle_late_finalizers"]
    return len(calls) == 2 and {plain(c) for c in calls} == {expected,LATE_RAW_CALL} and any(
        isinstance(s, ast.If) and plain(s.test) == "weak_callbacks != 0 or finalized != 0"
        and [plain(n) for n in s.body[:2]] == ["_recheck_batch(unreachable, count)", "collection_stw_start = " + expected]
        for s in collect.body
    )


def raw_handoff_valid(tree, collect):
    """Recognize the additional bounded callback window, including all depth tokens."""
    helper = next((n for n in tree.body if isinstance(n, ast.FunctionDef)
                   and n.name == "_settle_value_only_clear"), None)
    if helper is None or len(helper.body) != 3 or plain(helper.body[-1]) != "return collection_stw_start":
        return False
    loop = helper.body[1]
    if not isinstance(loop, ast.While) or plain(loop.test) != "i < count":
        return False
    # Only the exact held-record call may be made while both leases are absent.
    windows = [n for n in ast.walk(loop) if isinstance(n, ast.If) and
               any(plain(s) == OPENS for s in n.body)]
    if len(windows) != 1:
        return False
    seq = [plain(s) for s in windows[0].body]
    wanted = [
        "_close_deferred_drops(deferred_drops)",
        "table_depth: i64 = pcc_gc_default_table_release_held()", PAUSE_END, OPENS,
        "pcc_capi_clear_cext_object(load_ptr(record, _CALLBACK_OBJECT))",
        CLOSES, PAUSE_RESTART, "pcc_gc_default_table_reacquire_held(table_depth)",
        "_open_deferred_drops(deferred_drops)",
        "_revalidate_callback_holds(records, unreachable, count)",
        "_recheck_batch_mode(unreachable, count, 1)",
    ]
    if seq[-len(wanted):] != wanted or plain(loop.body[-1]) != "i = i + 1":
        return False
    if sum(isinstance(n, ast.Name) and n.id in PROTOCOL_NAMES for n in ast.walk(helper)) != 4:
        return False
    expected = RAW_CALL
    outer = [s for s in collect.body if isinstance(s, ast.If) and plain(s.test) == "raw_seen != 0"]
    calls = [n for n in ast.walk(collect) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
             and n.func.id == "_settle_value_only_clear"]
    return (len(outer) == len(calls) == 1 and plain(calls[0]) == expected and
            [plain(s) for s in outer[0].body] == [
                "if ptr_is_null(callback_holds) != 0:\n    callback_holds = _capture_callback_holds(unreachable, count)",
                "if finalized != 0:\n    _recheck_batch_mode(unreachable, count, 1)\n    collection_stw_start = " + LATE_RAW_CALL,
                "collection_stw_start = " + expected, "finalized = 1"])


def managed_handoff_valid(tree, collect):
    """The late managed resource clear is a separate, bounded callback window."""
    helper = next((n for n in tree.body if isinstance(n, ast.FunctionDef)
                   and n.name == "_settle_managed_buffers"), None)
    if helper is None:
        return False
    windows = [n for n in ast.walk(helper) if isinstance(n, ast.If) and
               any(plain(s) == OPENS for s in n.body)]
    if len(windows) != 1:
        return False
    seq = [plain(s) for s in windows[0].body]
    wanted = [
        "_close_deferred_drops(deferred_drops)",
        "table_depth: i64 = pcc_gc_default_table_release_held()", PAUSE_END, OPENS,
        "pcc_capi_managed_buffer_drop_record(buffer)",
        CLOSES, PAUSE_RESTART, "pcc_gc_default_table_reacquire_held(table_depth)",
        "_open_deferred_drops(deferred_drops)",
        "_revalidate_callback_holds(records, unreachable, count)",
        "_recheck_batch_mode(unreachable, count, 0)",
        "collection_stw_start = _settle_late_finalizers(records, unreachable, count, deferred_drops, collection_stw_start, 0)",
        "_retain_external_buffer_views()",
        "attempts = attempts + 1",
        "index = _pending_managed_buffer(unreachable, count, 0)",
        "continue",
    ]
    if seq[-len(wanted):] != wanted:
        return False
    if sum(isinstance(n, ast.Name) and n.id in PROTOCOL_NAMES for n in ast.walk(helper)) != 4:
        return False
    outer = [s for s in collect.body if isinstance(s, ast.If) and plain(s.test) == "managed_buffers != 0"]
    calls = [n for n in ast.walk(collect) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "_settle_managed_buffers"]
    return (len(outer) == len(calls) == 1 and plain(calls[0]) == MANAGED_CALL and
            [plain(s) for s in outer[0].body] == [
                "if ptr_is_null(callback_holds) != 0:\n    callback_holds = _capture_callback_holds(unreachable, count)",
                "collection_stw_start = " + MANAGED_CALL, "finalized = 1"] and
            collect.body.index(outer[0]) + 1 < len(collect.body) and
            plain(collect.body[collect.body.index(outer[0]) + 1]) ==
            "_prepare_memoryview_exports(unreachable, count)")


def translate(root=RUNTIME):
    trees = {}
    for name in sorted(os.listdir(root)):
        if name.endswith(".py"):
            with open(os.path.join(root, name), encoding="utf-8") as handle:
                trees[name] = ast.parse(handle.read(), name)
    collect = next(node for node in trees[SOURCE].body if isinstance(node, ast.FunctionDef) and node.name == "_collect")
    body = collect.body
    if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    texts = [plain(statement) for statement in body]
    stopped = texts.index(STOPPED[1]) if STOPPED[1] in texts else -1
    stops_first = stopped > 0 and texts[stopped - 1] == STOPPED[0] and texts[:stopped - 1] == [SLOT, f"if {READ}:\n    return 0"]
    begin = texts.index(BEGINS) if texts.count(BEGINS) == 1 else -1
    gives_way = stopped >= 0 and texts[stopped + 1:stopped + 2] == [GIVES_WAY]
    after = texts[stopped + 1 + gives_way:begin] if begin > stopped >= 0 else ["?"]
    begins_stopped = stops_first and after == [TIME, "pcc_gc_reclaim_retired_index_tables()", "pcc_gc_default_table_lock()"]
    ends, quiet_window = collection_paths(body[begin + 1:]) if begin >= 0 else (False, False)
    quiet_window = (quiet_window and late_handoff_valid(trees[SOURCE], collect)
                    and raw_handoff_valid(trees[SOURCE], collect)
                    and managed_handoff_valid(trees[SOURCE], collect))
    others = only_known_addresses(trees, body[0] if body else None)
    parts = [HEADER, ENTERS.format(answer="not collecting" if gives_way else "True")]
    for title, text, value in (
        ("begins_with_the_world_stopped", "The word becomes 1 in the stop that the thread has just made.", begins_stopped),
        ("keeps_it_while_finalizers_run", "The word remains set through each unlocked callback window.", quiet_window),
        ("ends_before_the_world_runs", "The word becomes 0 in the stop that ends the collection.", ends),
        ("nobody_else_writes", "No other function of the runtime writes the word.", others),
    ):
        parts.append(f'\n\ndef {title}() -> Bool:\n    """{text}"""\n    return {value}\n')
    return "".join(parts)


HEADER = '''"""Who may start a collection, read from the runtime.

Written by ``python -m pcc.proof.extract_collection_entry``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool
'''

ENTERS = '''

def enters(collecting: Bool) -> Bool:
    """Whether a thread that has stopped the world goes on with its collection."""
    return {answer}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
