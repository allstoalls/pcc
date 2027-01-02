"""Read what the thread kernel asks before a thread runs alone and before another one runs.

``python -m pcc.proof.extract_one_runs`` prints ``pcc/proof/one_runs_source.py``:
whether the word ``pcc_one_runs`` and the two counts of threads change where the
moves of ``one_runs.py`` say. A test repeats this.

This translator is trusted. It knows a thread that runs by the counts: a
registered one that is not counted as being in a blocking region. All changes of
the counts are under the world lock, which the callers hold from the question
to the change.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.extract_sole_thread import RUNTIME, runs_alone, says, without_text

KERNEL = "freestanding_thread_kernel_pthread.py"
WORD = "pcc_one_runs"
LIVE, OUT = "pcc_live_thread_count_py", "pcc_exited_thread_count_py"
ZERO, ONE = runs_alone(0), runs_alone(1)
COUNTS_OFF = "store_i32(global_addr('pcc_counts_alone'), 0, 0)"
IS_ONE = f"load_i32(global_addr('{WORD}'), 0) != 0"


def number(word):
    return f"_world_i64(global_addr('{word}'))"


BEGIN = [
    f"if {IS_ONE} or load_i32(global_addr('pcc_thread_world_stop_py'), 0) != 0 or "
    f"{number('pcc_one_runs_waiters_py')} != 0 or ({number(OUT)} != {number(LIVE)} - 1):\n    return",
    "_world_store_i64(global_addr('pcc_one_runs_thread_py'), _tls_i64(global_addr('pcc_tls_thread_id_py')))",
    "store_ptr(global_addr('pcc_allocator_alone_magazine'), 0, null())",
    "store_ptr(global_addr('pcc_alone_young_log'), 0, null())",
    "store_i32(global_addr('pcc_one_runs_holds'), 0, 0)", ONE, "pcc_publish_counts_alone()",
    "atomic_store_i32(global_addr('pcc_thread_stop_requested'), 0, 0, 'release')",
]
END = [
    f"if {number('pcc_one_runs_thread_py')} != _tls_i64(global_addr('pcc_tls_thread_id_py')):\n    return",
    COUNTS_OFF, ZERO, "_world_store_i64(global_addr('pcc_one_runs_thread_py'), 0)",
]
HOLDING = [f"if load_i32(global_addr('{WORD}'), 0) == 0:\n    return 0", "return load_i32(global_addr('pcc_one_runs_holds'), 0)"]
#: What a thread asks before it waits for the one that runs alone.
OTHER = [
    f"if load_i32(global_addr('pcc_thread_world_stop_py'), 0) != 0 or {number('pcc_one_runs_thread_py')} == 0:\n    return 0",
    "atomic_store_i32(global_addr('pcc_thread_stop_requested'), 0, 1, 'release')", "return 1",
]
WAITER = ["waiters = global_addr('pcc_one_runs_waiters_py')", "_world_store_i64(waiters, _world_i64(waiters) + change)"]
#: The loops that wait for it. The word stays 0 after them, for they end with the world lock held.
STOPPED = "load_i32(global_addr('pcc_thread_world_stop_py'), 0) != 0"
LOOPS = {
    "pcc_current_thread_id": f"thread_id == 0 and ({STOPPED} or _one_runs_other() != 0)",
    "_leave_exited": f"{STOPPED} and {number('pcc_stop_owner_thread_id_py')} != self_id or _one_runs_other() != 0",
}
#: A thread without its number is not known as the one that runs alone.
NAMELESS = "_tls_store_i64(global_addr('pcc_tls_thread_id_py'), 0)"
#: Any no-park scope, a container lock among them, or the scheduler's lock.
IN_A_LOCK = "load_i64(global_addr('pcc_tls_thread_state_py'), 0) & 281474993487871 != 0"
#: Where a thread ends to run alone, and whether it refuses a transaction before that.
ENDERS = {"pcc_thread_wait_poll", "_one_runs_turn", "_enter_exited", "pcc_thread_unregister_current"}
#: A thread leaves its region with the locks that it entered it with, and it enters with none.
BEGINNERS = {"_one_runs_turn", "_leave_exited"}
#: The only thread of a forked process.
FORKED = "_world_become_sole"
COUNTED = {"pcc_container_lock": 1, "pcc_container_lock_pair": 1, "pcc_container_unlock": -1, "pcc_container_unlock_pair": -1}


def calls(tree, name):
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call) and ast.unparse(node.func) == name]


def lines(body):
    return [ast.unparse(line) for line in without_text(body)]


def blocks(tree):
    for node in ast.walk(tree):
        for field in ("body", "orelse"):
            block = getattr(node, field, None)
            if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
                yield lines(block)


def refuses(function, test):
    """Whether the function ends at its top level if ``test`` holds, before it takes the world lock."""
    for line in without_text(function.body):
        if isinstance(line, ast.If) and isinstance(line.body[-1], ast.Return):
            parts = line.test.values if isinstance(line.test, ast.BoolOp) and isinstance(line.test.op, ast.Or) else [line.test]
            if test in [ast.unparse(part) for part in parts]:
                return True
        if "pthread_mutex_lock(lock)" == ast.unparse(line):
            return False
    return False


def after_a_call(functions, changes, call):
    """Whether each change of a count has the call before it in its block, and there is one."""
    found = 0
    for name, function in functions.items():
        for block in blocks(function):
            for index, line in enumerate(block):
                if line in changes:
                    found += 1
                    if not any(before.startswith(call) for before in block[:index]):
                        return False
    return found == len(changes)


def waits_first(functions):
    """Whether the two places that let a thread run wait in such a loop first, counted as waiting, and keep the world lock."""
    for name, test in LOOPS.items():
        body = without_text(functions[name].body)
        loops = [index for index, line in enumerate(body) if isinstance(line, ast.While)]
        if len(loops) != 1 or ast.unparse(body[loops[0]].test) != test or "pthread_cond_wait(cond, lock)" not in lines(body[loops[0]].body):
            return False
        text = [ast.unparse(line) for line in body]
        if any(isinstance(node, (ast.Break, ast.Return)) for node in ast.walk(body[loops[0]])):
            return False
        if "_one_runs_waiter(1)" not in text[:loops[0]] or "_one_runs_waiter(-1)" not in text[loops[0] + 1:]:
            return False
        after = text[loops[0] + 1:]
        changes = [index for index, line in enumerate(after) if any(wake in line for wake in WAKES)]
        given_up = [index for index, line in enumerate(after) if "pthread_mutex_unlock" in line or "pthread_cond_wait" in line]
        if len(changes) != 1 or not given_up or given_up[0] <= changes[0]:
            return False
    return lines(functions["_one_runs_other"].body) == OTHER and lines(functions["_one_runs_waiter"].body) == WAITER


def leaves_with_its_number(functions):
    """Whether each place that takes a thread's number away ends to run alone before."""
    places = [(block, index) for function in functions.values() for block in blocks(function) for index, line in enumerate(block) if line == NAMELESS]
    return len(places) == 1 and all("_one_runs_end()" in block[:index] for block, index in places)


def counts_change(word, text):
    return f"_world_store_i64(global_addr('{word}'), {text})"


WAKES = [counts_change(LIVE, f"{number(LIVE)} + 1"), counts_change(OUT, f"{number(OUT)} - 1")]
RESTS = [counts_change(LIVE, "live - 1"), counts_change(OUT, f"{number(OUT)} + 1")]
#: The first of these stands under a test of its own.
REST_LINES = [f"if live > 0:\n    {RESTS[0]}", RESTS[1]]


def no_other_change(functions, trees):
    """Whether the counts have no other writes than these, and the new ones of a forked process."""
    writes = [
        (name, ast.unparse(node)) for name, function in functions.items() for node in calls(function, "_world_store_i64")
        if ast.unparse(node.args[0]) in (f"global_addr('{LIVE}')", f"global_addr('{OUT}')")
    ]
    forked = [(FORKED, counts_change(LIVE, "1")), (FORKED, counts_change(OUT, "0"))]
    allowed = {"_world_i64", "load_i64", "atomic_rmw_i64", "define_global_i64", "_world_store_i64"}
    for tree in trees.values():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and node.args and ast.unparse(node.args[0]) in (
                    f"global_addr('{LIVE}')", f"global_addr('{OUT}')") and ast.unparse(node.func) not in allowed:
                return False
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "atomic_rmw_i64" and ast.unparse(node.args[1]) == f"global_addr('{LIVE}')" and ast.unparse(
                    node.args[3]) != "0":
                return False
    return sorted(text for name, text in writes if name != FORKED) == sorted(WAKES + RESTS) and [write for write in writes if write[0] == FORKED] == forked


def gate(step):
    sign = "+" if step > 0 else "-"
    return (
        f"if {IS_ONE}:\n    holds: int = load_i32(global_addr('pcc_one_runs_holds'), 0) {sign} 1\n"
        "    store_i32(global_addr('pcc_one_runs_holds'), 0, holds)\n    return"
    )


def translate(root=RUNTIME):
    trees = {}
    for name in sorted(os.listdir(root)):
        if name.endswith(".py"):
            with open(os.path.join(root, name), encoding="utf-8") as handle:
                trees[name] = ast.parse(handle.read(), name)
    functions = {node.name: node for node in trees[KERNEL].body if isinstance(node, ast.FunctionDef)}

    def users(name):
        return {user for user, function in functions.items() if calls(function, name)}

    begins = (
        lines(functions["_one_runs_begin"].body) == BEGIN and users("_one_runs_begin") == BEGINNERS
        and refuses(functions["_one_runs_turn"], IN_A_LOCK) and lines(functions["_leave_exited"].body)[0] == "if entered == 0:\n    return"
    )
    ends = (
        lines(functions["_one_runs_end"].body)[:4] == END and lines(functions["_one_runs_holding"].body) == HOLDING
        and users("_one_runs_end") == ENDERS and all(refuses(functions[name], "_one_runs_holding() != 0") for name in ENDERS)
    )
    counted = no_other_change(functions, trees)
    places = [(block, index) for tree in trees.values() for block in blocks(tree) for index, line in enumerate(block) if line == says(-1)]
    more = all(index > 1 and block[index - 2:index] == [COUNTS_OFF, ZERO] for block, index in places)
    first = [(block, index) for tree in trees.values() for block in blocks(tree) for index, line in enumerate(block) if line == says(1)]
    entered = all(block[index + 1:index + 2] == [ONE] for block, index in first)
    writes = [ast.unparse(node) for tree in trees.values() for name in ("store_i32", "atomic_store_i32") for node in calls(tree, name)
              if ast.unparse(node.args[0]) == f"global_addr('{WORD}')"]
    parts = [HEADER]
    for title, text, value in (
        ("begins_alone", "The word becomes 1 where no other thread runs, none waits to run and the caller holds no lock.", begins),
        ("ends_outside_transactions", "The word becomes 0 where the thread is inside no transaction that left its lock out.", ends),
        ("wakes_after_the_end", "Each place that lets a thread run waits before that until the word is 0.",
         counted and waits_first(functions)),
        ("rests_after_the_end", "Each place that takes a thread away writes the word 0 before.",
         counted and after_a_call(functions, REST_LINES, "_one_runs_end()") and leaves_with_its_number(functions)),
        ("lock_asks_the_word", "A lock is left out if the word is 1, and counted then, and the unlock asks the same.",
         all(lines(functions[name].body)[0] == gate(step) for name, step in COUNTED.items())),
        ("nobody_else_writes", "Every other write is a 0 where other threads may come to be, or a 1 where the process begins.",
         more and entered and sorted(writes) == sorted([ZERO] * (len(places) + 1) + [ONE] * (len(first) + 1))),
    ):
        parts.append(f'\n\ndef {title}() -> Bool:\n    """{text}"""\n    return {value}\n')
    return "".join(parts)


HEADER = '''"""What the thread kernel asks before a thread runs alone and before another one runs.

Written by ``python -m pcc.proof.extract_one_runs``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
