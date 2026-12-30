"""Project the actual collector orchestration left between the cut loops.

The existing disposal extractor translates the loops but puts this schedule
in a docstring. Reuse its actual cut, using the held-batch, rearm and clear
loops as phase calls with an explicitly separate semantic contract. Every
statement between those boundaries is interpreted by this small event
projection or rejected. The C ABI bindings and the three helper definitions
are checked. External effects are opaque events, not proved callees.

Generate with python -m pcc.proof.extract_collector_finalization_schedule.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import sys

from pcc.proof import extract
from pcc.proof.extract_collection_entry import TAIL_OPEN, TAIL_CLOSE, raw_handoff_valid, managed_handoff_valid, PAUSE_END, PAUSE_RESTART, LATE_CALL
from pcc.proof.extract_root_transfer import validate_bindings

SOURCE = Path(extract.RUNTIME) / "freestanding_gc_cycle_collector.py"

EXTERNAL = {
    "py_weakref_queue_gc0_batch": "(c_ptr, c_ptr, c_int64), c_int64",
    "py_weakref_run_queued_callbacks": "(c_ptr, c_int64), c_void",
    "py_weakref_clear_gc0_candidates": "(), c_int64",
    "pcc_gc_default_table_lock": "(), c_void",
    "pcc_gc_default_table_unlock": "(), c_void",
    "pcc_gc_default_table_release_held": "(), c_int64",
    "pcc_gc_default_table_reacquire_held": "(c_int64,), c_void",
    "pcc_thread_world_release_held": "(), c_int64",
    "pcc_thread_world_reacquire_held": "(c_int64,), c_void",
}
HELPERS = {
    "_collect": "pcc_gc_cycle_collect_impl",
    "_maybe_finalize_unreachable": "pcc_gc_cycle_maybe_finalize_unreachable",
    "_capture_callback_holds": "pcc_gc_cycle_capture_callback_holds",
    "_revalidate_callback_holds": "pcc_gc_cycle_revalidate_callback_holds",
    "_append_dropped_holds": "pcc_gc_cycle_append_dropped_holds",
    "_recheck_batch": "pcc_gc_cycle_recheck_batch",
    "_settle_late_finalizers": "pcc_gc_cycle_settle_late_finalizers",
    "_pending_finalizer_index": "pcc_gc_cycle_pending_finalizer_index",
    "_prepare_memoryview_exports": "pcc_gc_cycle_prepare_memoryview_exports",
}
MACROS = {"collect_hold", "collect_rearm", "collect_clear"}
UNIQUE = (set(EXTERNAL) - {"pcc_gc_default_table_lock", "pcc_gc_default_table_unlock"}) | {
    "_maybe_finalize_unreachable", "_recheck_batch", "_settle_late_finalizers", "_capture_callback_holds",
    "_revalidate_callback_holds", "_prepare_memoryview_exports", *MACROS,
}


def norm(node):
    return ast.dump(node, include_attributes=False)


def expr(text):
    return ast.parse(text, mode="eval").body


def call(node, text):
    return norm(node) == norm(expr(text))


def statement(node, text):
    return norm(node) == norm(ast.parse(text).body[0])


def require(test, detail):
    if not test:
        raise ValueError("collector finalization schedule: " + detail)


def bindings(tree):
    expected = {n: ("pcc.extern", n) for n in ("extern", "c_abi_export", "c_ptr", "c_int64", "c_void")}
    expected.update({n: ("pcc.unsafe", n) for n in ("stack_alloc", "store_ptr", "null")})
    expected.update({n: ("function", n) for n in HELPERS})
    validate_bindings(tree, expected)
    # Extern aliases are assignments, so also reject duplicate definitions,
    # import aliases, hidden module stores, and non-literal ABI declarations.
    seen = {n: [] for n in EXTERNAL}
    reserved = set(EXTERNAL) | set(HELPERS) | set(expected) | MACROS
    for s in tree.body:
        if isinstance(s, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            require(s.name not in EXTERNAL and s.name not in MACROS, "rebound effect " + s.name)
            continue
        for n in ast.walk(s):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id in seen:
                seen[n.id].append(s)
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                for alias in n.names:
                    name = alias.asname or alias.name.split(".")[0]
                    require(name not in EXTERNAL and name not in MACROS, "alias for effect " + name)
    for name, sig in EXTERNAL.items():
        wanted = ast.parse(f"{name} = extern({name!r}, {sig})").body[0]
        require(len(seen[name]) == 1 and norm(seen[name][0]) == norm(wanted), "ABI binding " + name)
    functions = {s.name: s for s in tree.body if isinstance(s, ast.FunctionDef)}
    for name, symbol in HELPERS.items():
        fn = functions[name]
        require([norm(d) for d in fn.decorator_list] == [norm(expr(f"c_abi_export({symbol!r})"))], "helper export " + name)
    whole = functions["_collect"]
    require(managed_handoff_valid(tree, whole), "managed resource callback scope")
    for n in ast.walk(whole):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            require(n.id not in reserved, "shadowed phase operation " + n.id)
        if isinstance(n, (ast.Import, ast.ImportFrom, ast.ClassDef, ast.AsyncFunctionDef)):
            raise ValueError("unsupported local binding in collector")
        if isinstance(n, ast.FunctionDef) and n is not whole:
            raise ValueError("unsupported nested collector helper")
    return functions


def named_calls(nodes, names):
    return [(n.func.id, n) for s in nodes for n in ast.walk(s)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in names]


def segment(source):
    tree = ast.parse(Path(source).read_text(encoding="utf-8"))
    functions = bindings(tree)
    whole = functions["_collect"]
    # The same source cutter that generates collector_disposal_source. It
    # checks its loop scopes and omitted statements and replaces the actual
    # loops, including the nested rearm, by calls to the existing interfaces.
    loops = extract.cut(whole, extract.LOOPS_OF[2])
    body = whole.body
    holds = [i for i, s in enumerate(body) if statement(s, "user_code = collect_hold(count, unreachable)")]
    clears = [i for i, s in enumerate(body) if statement(s, "collect_clear(count, unreachable)")]
    require(len(holds) == len(clears) == 1 and holds[0] < clears[0], "hold/clear boundaries")
    a, b = holds[0], clears[0] + 1
    # A second synchronized handoff belongs to the private survivor-release
    # tail, *after* collecting is cleared. Exclude only that exact tail from
    # the hold-to-clear call census.
    tail = TAIL_OPEN + ["_drain_deferred_drops(deferred_drops)", "cext_marks = load_ptr(cext_pending, 0)", "collect_release(survivor_count, survivors)", "if ptr_is_null(cext_marks) == 0:\n    free(cext_marks)", "free(survivors)",
                        TAIL_CLOSE, "return collected"]
    require([ast.unparse(s) for s in body[-len(tail):]] == tail, "private survivor handoff")
    require(not named_calls(body[:a] + body[b:-len(tail)], UNIQUE), "effect escaped hold/clear segment")
    relevant = body[a:b]
    # This event theorem is the slot-only (raw_seen = 0) projection.
    # The raw clear transaction has a separate source-bound scope proof.
    # Require its complete handoff before specializing the branch away.
    require(raw_handoff_valid(tree, whole), "value-only callback scope")
    raw_branches = [s for s in relevant if isinstance(s, ast.If) and ast.unparse(s.test) == "raw_seen != 0"]
    require(len(raw_branches) == 1, "value-only branch scope")
    relevant = [s for s in relevant if s is not raw_branches[0]]
    # This pre-existing theorem covers a batch without managed C resources.
    # The specialized branch is independently bound and checked by
    # managed_buffer_retirement and the collection-entry scope theorem.
    managed = [s for s in relevant if isinstance(s, ast.If) and ast.unparse(s.test) == "managed_buffers != 0"]
    require(len(managed) == 1, "managed resource branch")
    relevant = [s for s in relevant if s is not managed[0]]

    # Counted last-drop transfer has a separate TLS/queue proof. The
    # phase-order model keeps the exact open/close boundaries but need not
    # represent the private record's raw cells.
    setup = [
        "deferred_drops = stack_alloc(16)", "store_ptr(deferred_drops, 0, null())",
        "store_ptr(deferred_drops, 8, null())", "_open_deferred_drops(deferred_drops)",
    ]
    require([ast.unparse(s) for s in relevant[1:5]] == setup, "deferred drop setup")
    relevant = relevant[:1] + relevant[5:]
    from copy import deepcopy
    relevant = deepcopy(relevant)
    callback_blocks = [s for s in relevant if isinstance(s,ast.If) and
                       any(ast.unparse(n)=="_close_deferred_drops(deferred_drops)" for n in s.body)]
    require(len(callback_blocks)==1, "deferred drop callback window")
    cb = callback_blocks[0]
    seq = [ast.unparse(s) for s in cb.body]
    # Negative source controls intentionally rearrange callback events;
    # require each scope operation exactly once, and let the dedicated
    # source theorem prove their positions in the actual collector.
    for effect in ("_close_deferred_drops(deferred_drops)", "_open_deferred_drops(deferred_drops)", PAUSE_END, PAUSE_RESTART):
        require(seq.count(effect)==1, "deferred drop scope transfer")
        cb.body = [s for s in cb.body if ast.unparse(s)!=effect]
    # The late-settlement timestamp is threaded through an exact assignment.
    # Its interval ledger is independent of the graph phase event.
    late = [s for s in ast.walk(ast.Module(body=relevant,type_ignores=[]))
            if isinstance(s,ast.Assign) and ast.unparse(s)=="collection_stw_start = " + LATE_CALL]
    require(len(late)==1, "late settlement timing token")
    class ProjectLate(ast.NodeTransformer):
        def visit_Assign(self,node):
            if node is late[0]:
                return ast.copy_location(ast.parse("_settle_late_finalizers(callback_holds, unreachable, count, deferred_drops)").body[0],node)
            return node
    relevant = [ProjectLate().visit(s) for s in relevant]
    # Each critical operation occurs exactly once in source. An event is
    # repeated dynamically only if the actual supported source says so.
    seen = [name for name, _ in named_calls(relevant, UNIQUE)]
    require(len(seen) == len(UNIQUE) and set(seen) == UNIQUE, "missing or repeated critical phase operation")
    locks = {f.name: hashlib.sha256(norm(f).encode()).hexdigest() for f in loops if f.name in MACROS}
    locks.update({name: hashlib.sha256(norm(functions[name]).encode()).hexdigest()
                  for name in HELPERS if name != "_collect"})
    return relevant, locks


def number(n):
    require(type(n) is int and n >= 0, "unsupported literal")
    return f"nonneg({n})"


def scalar(node, env):
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return "Int", number(node.value)
    if isinstance(node, ast.Name) and node.id in env:
        return "Int", env[node.id]
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        op = node.ops[0]
        left, right = scalar(node.left, env), scalar(node.comparators[0], env)
        require(left[0] == right[0] == "Int", "comparison kinds")
        l, r = left[1], right[1]
        if isinstance(op, ast.Eq):
            return "Bool", f"({l} == {r})"
        if isinstance(op, ast.NotEq):
            return "Bool", f"(not ({l} == {r}))"
        if isinstance(op, ast.Gt):
            return "Bool", f"({r} < {l})"
        if isinstance(op, ast.Lt):
            return "Bool", f"({l} < {r})"
    if isinstance(node, ast.BoolOp):
        vals = [scalar(child, env) for child in node.values]
        require(all(v[0] == "Bool" for v in vals), "boolean guard")
        op = " or " if isinstance(node.op, ast.Or) else " and "
        return "Bool", "(" + op.join(v[1] for v in vals) + ")"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        typ, value = scalar(node.operand, env)
        require(typ == "Bool", "not kind")
        return "Bool", f"(not {value})"
    raise ValueError("unsupported collector guard " + ast.unparse(node))


def walk(stmts, env):
    if not stmts:
        return "End()"
    first, rest = stmts[0], stmts[1:]
    event = None
    local = dict(env)
    if isinstance(first, ast.If):
        typ, condition = scalar(first.test, env)
        require(typ == "Bool", "if condition")
        yes = walk([*first.body, *rest], env)
        no = walk([*first.orelse, *rest], env)
        return f"({yes} if {condition} else {no})"
    if isinstance(first, (ast.Assign, ast.AnnAssign)):
        targets = first.targets if isinstance(first, ast.Assign) else [first.target]
        require(len(targets) == 1 and isinstance(targets[0], ast.Name), "scalar assignment target")
        name, value = targets[0].id, first.value
        if isinstance(first, ast.AnnAssign):
            require(norm(first.annotation) == norm(expr("i64")), "native scalar annotation")
        if name == "user_code" and call(value, "collect_hold(count, unreachable)"):
            local[name] = "(nonneg(1) if user else nonneg(0))"
            event = f"HoldBatch({local[name]})"
        elif name == "pending_cell" and isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "stack_alloc" and len(value.args) == 1 and not value.keywords:
            require(isinstance(value.args[0], ast.Constant) and type(value.args[0].value) is int and value.args[0].value >= 0, "pending allocation size")
            event = f"PendingAllocate({value.args[0].value})"
        elif name == "weak_callbacks" and call(value, "py_weakref_queue_gc0_batch(pending_cell, unreachable, count)"):
            local[name] = "nonneg(weak)"
            event = "QueueWeak(nonneg(weak))"
        elif name == "callback_holds" and call(value, "null()"):
            pass
        elif name == "callback_holds" and call(value, "_capture_callback_holds(unreachable, count)"):
            event = "CaptureHolds()"
        elif name == "table_depth" and call(value, "pcc_gc_default_table_release_held()"):
            local[name] = "table-depth-token"
            event = "UnlockTable()"
        elif name == "depth" and call(value, "pcc_thread_world_release_held()"):
            local[name] = "depth"
            event = "ReleaseWorld(depth)"
        elif name == "finalized" and isinstance(value, ast.Constant) and type(value.value) is int and value.value in (0, 1):
            local[name] = number(value.value)
        else:
            raise ValueError("unsupported collector assignment " + ast.unparse(first))
    elif isinstance(first, ast.Expr) and isinstance(first.value, ast.Call) and isinstance(first.value.func, ast.Name):
        c = first.value
        name = c.func.id
        exact = {
            "py_weakref_run_queued_callbacks": ("py_weakref_run_queued_callbacks(pending_cell, 1)", "RunWeak()"),
            "_maybe_finalize_unreachable": ("_maybe_finalize_unreachable(callback_holds, count)", "FinalizeBatch()"),
            "_revalidate_callback_holds": ("_revalidate_callback_holds(callback_holds, unreachable, count)", "ValidateHolds()"),
            "_recheck_batch": ("_recheck_batch(unreachable, count)", "RecheckBatch()"),
            "_settle_late_finalizers": ("_settle_late_finalizers(callback_holds, unreachable, count, deferred_drops)", "SettleLate()"),
            "collect_rearm": ("collect_rearm(count, unreachable)", "RearmBatch()"),
            "_prepare_memoryview_exports": ("_prepare_memoryview_exports(unreachable, count)", "PrepareMemoryviewExports()"),
            "py_weakref_clear_gc0_candidates": ("py_weakref_clear_gc0_candidates()", "ClearLateWeak()"),
            "collect_clear": ("collect_clear(count, unreachable)", "ClearReferents()"),
        }
        if name in exact:
            wanted, event = exact[name]
            require(call(c, wanted), "phase call arguments " + name)
        elif name == "store_ptr" and len(c.args) == 3 and not c.keywords:
            base, off, val = c.args
            require(norm(base) == norm(expr("pending_cell")) and norm(val) == norm(expr("null()")),
                    "pending queue initialization")
            require(isinstance(off, ast.Constant) and type(off.value) is int and off.value >= 0, "pending offset")
            event = f"PendingNull({off.value})"
        elif name == "pcc_gc_default_table_reacquire_held":
            require(call(c, "pcc_gc_default_table_reacquire_held(table_depth)") and
                    env.get("table_depth") == "table-depth-token", "table depth token")
            event = "LockTable()"
        elif name == "pcc_thread_world_reacquire_held" and len(c.args) == 1 and not c.keywords:
            kind, value = scalar(c.args[0], env)
            require(kind == "Int", "world depth token")
            event = f"ReacquireWorld({value})"
        else:
            raise ValueError("unsupported collector effect " + ast.unparse(first))
    else:
        raise ValueError("unsupported collector statement " + ast.unparse(first))
    tail = walk(rest, local)
    return f"Step({event}, {tail})" if event is not None else tail


def translate(source=SOURCE):
    body, locks = segment(source)
    fingerprints = "\n".join(f"{name}: {value}" for name, value in sorted(locks.items()))
    return '''"""Actual collector schedule from hold through clear, generated from source.

The cut loops and helper functions are phase interfaces, not re-proved
callees. Their observed AST fingerprints:
''' + fingerprints + '''
"""
from __future__ import annotations
from pcc.proof.collector_finalization_events import (
    Schedule, End, Step, HoldBatch, PendingAllocate, PendingNull, QueueWeak, CaptureHolds, ValidateHolds, UnlockTable,
    ReleaseWorld, RunWeak, FinalizeBatch, ReacquireWorld, LockTable, RecheckBatch,
    SettleLate, RearmBatch, PrepareMemoryviewExports, ClearLateWeak, ClearReferents,
)
from pcc.proof.runtime import Bool, Int, Nat, nonneg


def schedule(weak: Nat, user: Bool, depth: Int) -> Schedule:
    return ''' + walk(body, {}) + "\n"


if __name__ == "__main__":
    sys.stdout.write(translate())
