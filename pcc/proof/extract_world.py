"""Write the sections of the stop protocol as checked definitions.

``python -m pcc.proof.extract_world`` reads the thread kernel's source and
prints ``pcc/proof/world_source.py``. A test repeats this, so the source cannot
change without its proofs being checked against the new text.

This translator is trusted, so it is small and refuses what it does not know.
A section is what a thread does from the moment it has the world mutex, by
taking it or by returning from a wait, until it gives the mutex up. Each
becomes a function from the words that the mutex guards and the thread's own
words to the same words and the way in which the section ends. Subtraction
below zero is ``Below``, which no theorem about a section allows.

What the translation leaves out is printed in the generated file. So are the
helpers that it reads as one step, so that a change to one is seen.
"""
from __future__ import annotations

import ast
import os
import re
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
SOURCE = "freestanding_thread_kernel_pthread.py"

#: function, and the names of its sections in the order of the source
SECTIONS = (
    ("pcc_current_thread_id", ("register",)),
    ("pcc_thread_safepoint", ("poll",)),
    ("pcc_stop_the_world", ("ask", "await_others")),
    ("pcc_resume_world", ("let_go",)),
    ("_enter_exited", ("go_out",)),
    ("_leave_exited", ("come_in",)),
    ("pcc_thread_unregister_current", ("leave_for_good",)),
    ("_world_become_sole", ("go_alone",)),
)
WORDS = {
    "pcc_thread_world_stop_py": "stop", "pcc_thread_stop_requested": "requested", "pcc_stop_owner_thread_id_py": "owner",
    "pcc_stop_depth_py": "depth", "pcc_stop_epoch_py": "epoch", "pcc_parked_thread_count_py": "parked",
    "pcc_exited_thread_count_py": "exited", "pcc_live_thread_count_py": "live", "pcc_next_thread_id_py": "next",
}
OWN = {"pcc_tls_thread_id_py": "name", "pcc_tls_parked_epoch_py": "slept"}
FIELDS = {"w": tuple(WORDS.values()), "o": ("name", "bit", "slept", "mark")}
RECORDS = {"w": "Words", "o": "Own"}

#: helpers that are read as one step
HELPERS = (
    "_suspend_permitted", "_in_blocking_region", "_state_parked", "_state_set_parked", "_thread_record_mark", "pcc_thread_is_running",
    "_tls_i64", "_tls_store_i64", "_world_i64", "_world_store_i64",
)
#: A thread that runs alone among several (pcc/proof/one_runs.py) is asked with
#: the request word to let others run. No theorem here says anything about a
#: request while the world runs, and these functions leave it alone otherwise.
ALONE = ("_one_runs_begin", "_one_runs_ask", "_one_runs_other", "_one_runs_turn")
RUNS = "load_i32(global_addr('pcc_thread_world_stop_py'), 0)"
#: The reason to wait of a thread that finds another one alone, beside those below.
OTHER = "_one_runs_other() != 0"
ALSO = f"while ... or {OTHER}: a thread waits also while another one runs alone"

LOADS = ("load_i32", "_world_i64", "_tls_i64", "atomic_load_i32")
STORES = {"_world_store_i64": 1, "_tls_store_i64": 1, "atomic_store_i32": 2}

#: Statements that change none of these words. They signal waiting threads,
#: publish stack roots, count waiting newcomers, keep the list of threads, or
#: keep a trace. The order of
#: a section's writes is the source's, and nobody sees them before it ends.
LEFT_OUT = (
    "waiting_for_admission = 0",
    """if waiting_for_admission == 0:
    _world_store_i64(global_addr('pcc_registration_waiter_count_py'), _world_i64(global_addr('pcc_registration_waiter_count_py')) + 1)
    waiting_for_admission = 1""",
    """if waiting_for_admission != 0:
    _world_store_i64(global_addr('pcc_registration_waiter_count_py'), _world_i64(global_addr('pcc_registration_waiter_count_py')) - 1)""",
    "state_slot = global_addr('pcc_tls_thread_state_py')",
    "store_i64(state_slot, 0, load_i64(state_slot, 0) | 562949953421312)",
    "pcc_allocator_thread_cache_enter()",
    "pcc_cond_broadcast(global_load_ptr('pcc_world_cond_py'))",
    "pcc_cond_broadcast(cond)",
    """if trace_epoch != epoch:
    if ptr_is_null(trace_records):
        trace_records = stack_alloc(128)
    if trace_count < 8:
        store_i64(trace_records, trace_count * 16, epoch)
        store_i64(trace_records, trace_count * 16 + 8, 0)
    trace_count = trace_count + 1
    trace_epoch = epoch""",
    "_notify_stop_owner_ready()",
    """if trace_count <= 8:
    offset: int = (trace_count - 1) * 16 + 8
    store_i64(trace_records, offset, load_i64(trace_records, offset) + 1)""",
    """if atomic_load_i32(global_addr('pcc_thread_conservative_roots_enabled'), 0, 'acquire') != 0:
    _thread_snapshot_roots(global_load_ptr('pcc_tls_thread_record_py'))""",
    "ready = global_load_ptr('pcc_world_ready_cond_py')",
    "global_store_ptr('pcc_world_active_ready_cond_py', ready)",
    "global_store_ptr('pcc_world_active_ready_cond_py', null())",
    "unregistered: int = load_i64(state_slot, 0)",
    """if unregistered & 562949953421312 != 0:
    store_i64(state_slot, 0, unregistered - 562949953421312)""",
    "_thread_record_unlink()",
    "ready = global_load_ptr('pcc_world_active_ready_cond_py')",
    """if not ptr_is_null(ready):
    _signal_stop_owner_when_ready(ready)""",
    "_thread_records_keep_own()",
    "_world_store_i64(global_addr('pcc_registration_waiter_count_py'), 0)",
    "_world_store_i64(global_addr('pcc_one_runs_waiters_py'), 0)",
    "_one_runs_waiter(1)",
    "_one_runs_waiter(-1)",
    "_one_runs_begin()",
    "_one_runs_end()",
    "_one_runs_ask()",
    ALSO,
)


class Unsupported(Exception):
    def __init__(self, node, what):
        super().__init__(f"line {getattr(node, 'lineno', 0)}: {what}")


def called(node, *names):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in names


def is_call(statement, name):
    return isinstance(statement, ast.Expr) and called(statement.value, name)


def symbol(node):
    if called(node, "global_addr") and isinstance(node.args[0], ast.Constant):
        return node.args[0].value
    return None


def place(node):
    """The guarded or own word that a load or a store names."""
    name = symbol(node)
    if name in WORDS:
        return "w", WORDS[name]
    if name in OWN:
        return "o", OWN[name]
    raise Unsupported(node, f"the word {ast.unparse(node)}")


class Section:
    def __init__(self, seen, last=None):
        self.seen = seen  # the statements left out so far
        self.last = last  # what follows the last statement, for a part of a section
        self.waits = False  # whether the test read now is that of a loop that waits

    def store(self, record, field, value, rest):
        fields = ", ".join(value if name == field else f"{record}.{name}" for name in FIELDS[record])
        return f"then({RECORDS[record]}({fields}), lambda {record}: {rest})"

    def block(self, body, names):
        if not body and self.last:
            return self.last
        if not body:
            raise Unsupported(None, "a section that does not give up the mutex")
        first, rest = body[0], body[1:]
        text = ast.unparse(first)
        if text in LEFT_OUT:
            self.seen.add(text)
            return self.block(rest, names)
        if is_call(first, "pthread_mutex_unlock"):
            return self.end(rest, names)
        if isinstance(first, (ast.Assign, ast.AnnAssign)):
            target = first.targets[0] if isinstance(first, ast.Assign) else first.target
            if first.value is None or not isinstance(target, ast.Name):
                raise Unsupported(first, "this assignment")
            return self.value(first.value, names, lambda v: f"then({v}, lambda {target.id}: {self.block(rest, names | {target.id})})")
        if isinstance(first, ast.If):
            return self.conditional(first, rest, names)
        if isinstance(first, ast.While):
            waits = [i for i, item in enumerate(first.body) if is_call(item, "pthread_cond_wait")]
            if len(waits) != 1 or first.orelse:
                raise Unsupported(first, "a loop that does not wait once")
            body = Section(self.seen, "Waits(w, o)").block(first.body[:waits[0]], names)
            self.waits = True
            text, below = self.test(first.test, names)
            self.waits = False
            return self.reached(text, below, lambda c: f"({body} if {c} else {self.block(rest, names)})")
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Call):
            call = first.value
            if called(call, *STORES):
                record, field = place(call.args[0])
                if len(call.args) > 2 and ast.unparse(call.args[1]) != "0":
                    raise Unsupported(first, "a store beside a word")
                return self.value(call.args[STORES[call.func.id]], names, lambda v: self.store(record, field, v, self.block(rest, names)))
            if called(call, "_state_set_parked"):
                return self.store("o", "bit", str(self.number(call.args[0])), self.block(rest, names))
            if called(call, "_thread_record_mark"):
                return self.store("o", "mark", str(self.number(call.args[0])), self.block(rest, names))
            if called(call, "_thread_record_link"):
                return self.store("o", "mark", "0", self.block(rest, names))
        raise Unsupported(first, text)

    def conditional(self, node, rest, names):
        if called(getattr(node.test, "left", None), "_suspend_permitted"):
            if ast.unparse(node.test) != "_suspend_permitted(lock) == 0" or node.orelse or not isinstance(node.body[0], ast.Return):
                raise Unsupported(node, "this use of _suspend_permitted")
            return f"(Fails() if barred or o.mark == 2 else {self.block(rest, names)})"
        if node.orelse:
            raise Unsupported(node, "an else")
        if any(is_call(item, "pthread_mutex_unlock") for item in node.body):
            return self.guarded(node.test, names, lambda c: f"({self.block(node.body, names)} if {c} else {self.block(rest, names)})")
        one = node.body[0]
        if len(node.body) == 1 and isinstance(one, ast.Assign) and one.targets[0].id in names:
            name = one.targets[0].id
            return self.guarded(node.test, names, lambda c: self.value(
                one.value, names, lambda v: f"then({v} if {c} else {name}, lambda {name}: {self.block(rest, names)})"))
        changed = {target.id for item in node.body for part in ast.walk(item) if isinstance(part, (ast.Assign, ast.AnnAssign))
                   for target in (part.targets if isinstance(part, ast.Assign) else [part.target]) if isinstance(target, ast.Name)}
        if changed & names or "Below()" in Section(self.seen, "Both(w, o)").block(node.body, names):
            # This part changes a name or may end the section, so what follows is written on both ways.
            return self.guarded(node.test, names, lambda c: (
                f"({self.block(node.body + rest, names)} if {c} else {self.block(rest, names)})"))
        body = Section(self.seen, "Both(w, o)").block(node.body, names)
        return self.guarded(node.test, names, lambda c: (
            f"onward({body} if {c} else Both(w, o), lambda w: lambda o: {self.block(rest, names)})"))

    def end(self, rest, names):
        """After the unlock a section only returns. The guarded words are out of reach."""
        for item in rest:
            for node in ast.walk(item):
                if symbol(node) in WORDS or symbol(node) in OWN or called(node, *STORES, "_state_set_parked", "_thread_record_mark"):
                    raise Unsupported(item, "a guarded word after the unlock")
            if isinstance(item, ast.Return):
                if item.value is None:
                    break
                if ast.unparse(item.value) == "-1":
                    return "Refused(w, o)"
                return self.value(item.value, names, lambda v: f"Leaves(w, o, {v})")
            if is_call(item, "pcc_platform_abort"):
                return "Fails()"
        return "Leaves(w, o, 0)"

    # -- expressions ---------------------------------------------------------

    def number(self, node):
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return node.value
        raise Unsupported(node, "a number is expected")

    def value(self, node, names, then):
        if isinstance(node, ast.Constant):
            return then(str(self.number(node)))
        if isinstance(node, ast.Name) and node.id in names:
            return then(node.id)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return self.value(node.left, names, lambda a: self.value(node.right, names, lambda b: then(f"({a} + {b})")))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
            return self.value(node.left, names, lambda a: self.value(node.right, names, lambda b: (
                f"(Below() if {a} < {b} else {then(f'monus({a}, {b})')})")))
        if called(node, *LOADS):
            if len(node.args) > 1 and ast.unparse(node.args[1]) != "0":
                raise Unsupported(node, "a load beside a word")
            return then(".".join(place(node.args[0])))
        if called(node, "_state_parked"):
            return then("o.bit")
        if ast.unparse(node) == "load_i64(record, 16)":
            return then("o.mark")
        raise Unsupported(node, f"{ast.unparse(node)} as a value")

    def guarded(self, node, names, then):
        """A statement that begins with a test, whose subtractions must not go below zero."""
        return self.reached(*self.test(node, names), then)

    def reached(self, text, below, then):
        return f"(Below() if {below} else {then(text)})" if below else then(text)

    def test(self, node, names):
        """The test, and when a subtraction in it is reached that goes below zero."""
        if isinstance(node, ast.BoolOp) and ast.unparse(node.values[-1]) == OTHER:
            if not isinstance(node.op, ast.Or) or len(node.values) != 2 or not self.waits:
                raise Unsupported(node, "this use of _one_runs_other")
            self.seen.add(ALSO)
            return self.test(node.values[0], names)
        if isinstance(node, ast.BoolOp):
            word = "and" if isinstance(node.op, ast.And) else "or"
            parts, belows = zip(*(self.test(value, names) for value in node.values))
            reached = [
                " and ".join([*(part if word == "and" else f"not {part}" for part in parts[:i]), below])
                for i, below in enumerate(belows) if below
            ]
            return f"({f' {word} '.join(parts)})", " or ".join(f"({one})" for one in reached)
        text = ast.unparse(node)
        if text == "pcc_thread_no_park_depth() != 0":
            return "barred", ""
        if text == "pcc_thread_is_running() == 0":
            return "(o.name == 0 or not (o.mark == 0))", ""
        signs = {
            ast.Eq: "({a} == {b})", ast.NotEq: "(not ({a} == {b}))", ast.Lt: "({a} < {b})", ast.LtE: "({a} <= {b})", ast.Gt: "({b} < {a})",
        }
        if not isinstance(node, ast.Compare) or len(node.ops) != 1 or type(node.ops[0]) not in signs:
            raise Unsupported(node, f"{text} as a test")
        (a, one), (b, two) = self.operand(node.left, names), self.operand(node.comparators[0], names)
        return signs[type(node.ops[0])].format(a=a, b=b), one or two

    def operand(self, node, names):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
            left, right = self.value(node.left, names, str), self.value(node.right, names, str)
            return f"monus({left}, {right})", f"{left} < {right}"
        return self.value(node, names, str), ""


def after_lock(function):
    places = [i for i, item in enumerate(function.body) if is_call(item, "pthread_mutex_lock")]
    if len(places) != 1:
        raise Unsupported(function, "a function that does not take the mutex once")
    return function.body[:places[0]], function.body[places[0] + 1:]


def turns(body):
    """The section after the lock, and one for the return from each wait."""
    yield body
    for i, item in enumerate(body):
        if isinstance(item, ast.While):
            (at,) = [j for j, inner in enumerate(item.body) if is_call(inner, "pthread_cond_wait")]
            yield item.body[at + 1:] + body[i:]


def sections(function, titles, seen):
    before, body = after_lock(function)
    known = {
        item.targets[0].id for item in before if isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name)
        and ast.unparse(item.value) == "pcc_current_thread_id()"
    } | {
        item.target.id for item in before if isinstance(item, ast.AnnAssign)
        and ast.unparse(item.value) == "_tls_i64(global_addr('pcc_tls_thread_id_py'))"
    }
    found = []
    for turn in turns(body):
        text = Section(seen).block(turn, known)
        for name in known:
            text = f"then(o.name, lambda {name}: {text})"
        if text not in found:
            found.append(text)
    if len(found) != len(titles):
        raise Unsupported(function, f"{len(found)} sections")
    return dict(zip(titles, found))


def adds_nothing(node):
    """A read that is written as an addition of 0, for its memory order."""
    return called(node, "atomic_rmw_i64") and ast.unparse(node.args[0]) == "'add'" and ast.unparse(node.args[3]) == "0"


def leaves_a_stop_alone(function):
    """Whether the function changes no word but the request, and a request only where it found that the world runs."""
    writes = [node for node in ast.walk(function) if isinstance(node, ast.Call) and "store" in ast.unparse(node.func)
              and node.args and symbol(node.args[0]) in {**WORDS, **OWN}]
    if len(writes) != 1 or symbol(writes[0].args[0]) != "pcc_thread_stop_requested":
        return False
    for block in (getattr(node, "body", None) for node in ast.walk(function)):
        for index, line in enumerate(block if isinstance(block, list) else ()):
            if isinstance(line, ast.Expr) and line.value is writes[0]:
                # The test around the store, or one before it that returns.
                asked = [node.test for node in ast.walk(function) if isinstance(node, ast.If) and node.body is block]
                if asked:
                    return f"{RUNS} == 0" in parts(asked[0], ast.And)
                return any(isinstance(item, ast.If) and isinstance(item.body[-1], ast.Return) and f"{RUNS} != 0" in parts(item.test, ast.Or)
                           for item in block[:index])
    return False


def parts(test, kind):
    return [ast.unparse(part) for part in (test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, kind) else [test])]


def writers(root):
    """The functions of the runtime that change a word of the protocol."""
    found = set()
    for name in sorted(os.listdir(root)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(root, name), encoding="utf-8") as handle:
            text = handle.read()
        if not re.search("|".join([*WORDS, *OWN, "_state_set_parked", "_thread_record_mark"]), text):
            continue
        for function in ast.walk(ast.parse(text, name)):
            if isinstance(function, ast.FunctionDef):
                for node in ast.walk(function):
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and (
                        "load" not in node.func.id and any(symbol(argument) in {**WORDS, **OWN} for argument in node.args)
                        or node.func.id in ("_state_set_parked", "_thread_record_mark")
                    ) and node.func.id not in LOADS and not adds_nothing(node):
                        found.add(function.name)
    return found


HEADER = '''"""The sections of the stop protocol, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_world``. Do not edit: change
``{source}`` and write it again.

``barred`` says that the thread holds the scheduler's lock or may not park.

These helpers are read as one step:

{helpers}

The sections are translated without these statements:

{omitted}
"""
from __future__ import annotations

from pcc.proof.prelude import Both, monus
from pcc.proof.runtime import Bool
from pcc.proof.world_words import Below, Fails, Leaves, Own, Private, Refused, Shared, Turn, Waits, Words, onward, then


'''


def translate(root=RUNTIME):
    with open(os.path.join(root, SOURCE), encoding="utf-8") as handle:
        functions = {item.name: item for item in ast.parse(handle.read(), SOURCE).body if isinstance(item, ast.FunctionDef)}
    listed = {name for name, _ in SECTIONS} | set(ALONE)
    for name in ALONE:
        if not leaves_a_stop_alone(functions[name]):
            raise Unsupported(functions[name], f"{name} changes a request of a stopped world")
    if writers(root) != listed:
        raise Unsupported(None, f"these functions change the protocol's words: {sorted(writers(root) ^ listed)}")
    seen, lines = set(), []
    for name, titles in SECTIONS:
        for title, text in sections(functions[name], titles, seen).items():
            lines.append(f"def {title}(barred: Bool, w: Shared, o: Private) -> Turn:\n    return {text}\n")
    if seen != set(LEFT_OUT):
        raise Unsupported(None, f"these are not there: {sorted(set(LEFT_OUT) - seen)}")

    def shown(texts):
        return "\n\n".join("\n".join(f"    {line}".rstrip() for line in text.splitlines()) for text in texts)

    helpers = []
    for name in HELPERS:
        one = functions[name]
        one.decorator_list = []
        if ast.get_docstring(one):
            one.body = one.body[1:]
        helpers.append(ast.unparse(one))
    return HEADER.format(source=SOURCE, helpers=shown(helpers), omitted=shown(LEFT_OUT)) + "\n\n".join(lines)


if __name__ == "__main__":
    sys.stdout.write(translate())
