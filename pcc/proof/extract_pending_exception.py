"""Read what the runtime answers to compiled code that asks for a pending exception.

``python -m pcc.proof.extract_pending_exception`` reads ``py_err_occurred``, the
two functions that change the exception of a thread and the backend's tables of
such predicates and prints ``pcc/proof/pending_exception_source.py``. A test
repeats this.

This translator is trusted. It takes a function whose body is a run of
``if <a word or a slot> is 0: return <number>`` and a last ``return <number>``:
such a body calls nothing and writes nothing. The first word must be the one
that the table names for the function.

A function that stores the slot must read whether it holds an exception before
the store, and tell ``_exc_pending_transition`` that and whether it holds one
after it; what else the function does is left out. The slot's address may go
only to what registers it as a root and to the collector's read, which changes
no slot.
"""
from __future__ import annotations

import ast
import os
import re
import sys

from pcc.backend.self_backend_call_flags import IS_THREAD_WORD_SET, ZERO_WHILE_CLEAR
from pcc.proof.extract_sole_thread import RUNTIME, without_text

FILE = "py_substrate.py"
NAME = "py_err_occurred"
COUNT = re.compile(r"atomic_load_i64\(global_addr\('(\w+)'\), (\d+), 'relaxed'\) == 0")
WORD = "py_tls_current_exc_storage"
SLOT = f"ptr_is_null(global_load_ptr('{WORD}'))"
ADDRESS = f"global_addr('{WORD}')"
TRANSITION = """def _exc_pending_transition(was_set: int, now_set: int) -> None:
    if was_set != now_set:
        atomic_rmw_i64('add', global_addr('{symbol}'), {offset}, now_set - was_set, 'relaxed')"""
# For each function that changes the slot: its statements that name the slot,
# the count or a value read from them, and how it is written for the checker.
WRITERS = {
    "py_tls_exc_set": ("""\
was_set: int = 1
if ptr_is_null(global_load_ptr('py_tls_current_exc_storage')):
    was_set = 0
if ptr_is_null(exc) == 0:
    global_store_ptr('py_tls_current_exc_storage', exc)
    _exc_pending_transition(was_set, 1)
    return
global_store_ptr('py_tls_current_exc_storage', null())
_exc_pending_transition(was_set, 0)""", """\
def py_tls_exc_set(count: Nat, pending: Bool, given: Bool) -> Nat:
    \"\"\"The count after it. ``given``: the argument is an exception, which the
    slot then holds; else the slot is empty.\"\"\"
    if given:
        return transition(count, number(pending), 1)
    return transition(count, number(pending), 0)
"""),
    "py_tls_exc_swap_slot": ("""\
if ptr_is_null(handle) != 0 and ptr_is_null(load_ptr(slot, 0)) != 0 and (ptr_is_null(global_load_ptr('py_tls_current_exc_storage')) != 0):
    return
incoming = pcc_gc_load_ptr(null(), slot)
previous = pcc_gc_load_ptr(null(), global_addr('py_tls_current_exc_storage'))
global_store_ptr('py_tls_current_exc_storage', incoming)
empty: int = ptr_is_null(incoming)
was_set: int = 1
if ptr_is_null(previous):
    was_set = 0
now_set: int = 1
if empty != 0:
    now_set = 0
_exc_pending_transition(was_set, now_set)""", """\
def py_tls_exc_swap_slot(count: Nat, pending: Bool, given: Bool, rooted: Bool) -> Nat:
    \"\"\"The count after it. ``given``: the caller's slot held an exception,
    which this thread's slot then holds; else this thread's slot is empty.
    ``rooted``: the slot is registered as a root.\"\"\"
    if not given and not pending and not rooted:
        return count
    return transition(count, number(pending), number(given))
"""),
}
HEADER = '''"""What compiled code asks after a call that may raise, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_pending_exception``. Do not edit:
change the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def py_err_occurred(count: Nat, pending: Bool) -> Nat:
    """``count`` is the word of ``{symbol}`` at byte {offset}, as it is read
    here; ``pending``: this thread's slot holds an exception."""
'''
COUNTED = '''

def number(holds: Bool) -> Nat:
    if holds:
        return 1
    return 0


def transition(count: Nat, was_set: Nat, now_set: Nat) -> Nat:
    """The count after ``_exc_pending_transition``."""
    if was_set == now_set:
        return count
    if count + now_set < was_set:
        # Below 0: the theorems leave no such count.
        return 0
    return count + now_set - was_set


'''


class Unsupported(Exception):
    pass


def answer_of(statement):
    if isinstance(statement, ast.Return) and isinstance(statement.value, ast.Constant) and type(statement.value.value) is int:
        return statement.value.value
    raise Unsupported(ast.unparse(statement))


def about_the_slot(statements, names):
    """The statements that name the slot, the count or one of ``names``, and
    those that return early, without the others and without the ones that end
    the process."""
    kept = []
    for statement in statements:
        text = ast.unparse(statement)
        if isinstance(statement, ast.If) and not statement.orelse:
            inner = about_the_slot(statement.body, names)
            if inner and "pcc_platform_abort()" not in [ast.unparse(part) for part in statement.body]:
                kept.append(ast.If(statement.test, inner, []))
        elif isinstance(statement, ast.Return):
            kept.append(statement)
        elif isinstance(statement, (ast.Assign, ast.AnnAssign)):
            target = statement.target if isinstance(statement, ast.AnnAssign) else statement.targets[0]
            if ast.unparse(target) in names or WORD in text and "register_handle" not in text:
                kept.append(statement)
        elif WORD in text or "_exc_pending_transition" in text:
            if "register_handle" not in text:
                kept.append(statement)
    return kept


def writers(module):
    """The functions that change the slot, written for the checker."""
    parts = []
    for node in module.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        text = ast.unparse(node)
        stores = f"global_store_ptr('{WORD}'" in text
        others = text.count(ADDRESS) - text.count(f"pcc_gc_scheduler_root_register_handle({ADDRESS})") - text.count(
            f"pcc_gc_load_ptr(null(), {ADDRESS})")
        if stores != (node.name in WRITERS) or others:
            raise Unsupported(node.name)
        if not stores:
            continue
        expected, written = WRITERS[node.name]
        found = about_the_slot(without_text(node.body), ("was_set", "now_set", "empty", "incoming", "previous"))
        if "\n".join(ast.unparse(part) for part in found) != expected:
            raise Unsupported("\n".join(ast.unparse(part) for part in found))
        parts.append(written)
    if len(parts) != len(WRITERS):
        raise Unsupported(f"functions that change {WORD}")
    return "\n\n".join(parts)


def translate(root=RUNTIME, table=ZERO_WHILE_CLEAR, words=IS_THREAD_WORD_SET):
    if list(table) != [NAME] or words != {NAME: WORD}:
        raise Unsupported(f"the tables' functions: {list(table)}, {words}")
    with open(os.path.join(root, FILE), encoding="utf-8") as handle:
        module = ast.parse(handle.read(), FILE)
    found = [node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == NAME]
    if len(found) != 1 or found[0].args.args:
        raise Unsupported(NAME)
    body = without_text(found[0].body)
    lines, place = [], None
    for index, statement in enumerate(body[:-1]):
        if not isinstance(statement, ast.If) or statement.orelse or len(statement.body) != 1:
            raise Unsupported(ast.unparse(statement))
        test, answer = ast.unparse(statement.test), answer_of(statement.body[0])
        counted = COUNT.fullmatch(test)
        if counted and index == 0:
            place = counted[1], int(counted[2])
            lines.append(f"    if count == 0:\n        return {answer}")
        elif test == SLOT:
            lines.append(f"    if not pending:\n        return {answer}")
        else:
            raise Unsupported(test)
    if place != table[NAME]:
        raise Unsupported(f"{NAME} asks {place} first, the backend {table[NAME]}")
    lines.append(f"    return {answer_of(body[-1])}")
    changes = [node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "_exc_pending_transition"]
    if len(changes) != 1:
        raise Unsupported("_exc_pending_transition")
    changes[0].body = without_text(changes[0].body)
    if ast.unparse(changes[0]) != TRANSITION.format(symbol=place[0], offset=place[1]):
        raise Unsupported(ast.unparse(changes[0]))
    return (HEADER.format(symbol=place[0], offset=place[1]) + "\n".join(lines) + "\n" + COUNTED + writers(module))


if __name__ == "__main__":
    sys.stdout.write(translate())
