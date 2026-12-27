"""Write how a dead instance is freed as checked definitions.

``python -m pcc.proof.extract_frees`` reads the end of ``py_instance_dealloc``
and the functions that it calls and prints ``pcc/proof/free_source.py``. A test
repeats this, so the source cannot change without its proofs being checked
against the new text.

This translator is trusted, so it is small and refuses what it does not know.
The proofs need only the order of the questions and the steps, not what a step
does. So each question and each step is a field of ``Steps``, and a state is of
any type. A step may also contain what other threads did meanwhile.
"""
from __future__ import annotations

import ast
import os
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
BACKEND, CLASSES = "py_gc_backend.py", "py_class_create.py"

#: A test that only reads, and its name.
ASKS = {
    "load_i32(global_addr('pcc_gc_free_watch_used'), 0) != 0": "r.watched(s)",
    "load_i32(global_addr('pcc_gc_free_watch_used'), 0) == 0": "not r.watched(s)",
    "_gc0_terminal_free_has_no_metadata(o) != 0": "r.plain(s)",
    "_gc0_terminal_free_has_no_metadata(o) == 0": "not r.plain(s)",
    "ptr_eq(o, global_load_ptr('pcc_gc_last_noted_free')) == 0": "not r.noted(s)",
}
#: A test that is a step as well, its name, and whether the test holds when the step was done.
TRIES = {
    "pcc_allocator_object_retire_live(o) == 0": ("r.retire(s)", False),
    "pcc_gc_pointer_unregister(o) < 0": ("r.unregister(s)", False),
    "pcc_gc_free_dead_instance(o) != 0": ("free_dead_instance(r, s)", True),
}
ACTS = {
    "py_gc_untrack(o)": "r.untrack(s)",
    "free(o)": "r.release(s)",
    "pcc_gc_note_object_freeing(o)": "note_object_freeing(r, s)",
    "pcc_gc_free_object_memory(o)": "free_object_memory(r, s)",
}
#: Tests about ``o`` itself, which is an object here, and the first call of all.
SKIPPED = {
    "ptr_is_null(o) != 0", "is_tagged_int(o) != 0", "load_i32(global_addr('pcc_gc_config_initialized'), 0) == 0",
}
#: What only the one thread of a process does. lone_death.py says that it is what follows.
ALONE = {
    "if pcc_gc_frees_unnoted() != 0:\n    py_gc_untrack(o)\n    return _free_alone(o)",
    "if _free_alone(o) != 0:\n    return",
}
#: The start of the evidence for a free watch, which is one step.
EVIDENCE = "watch = global_load_ptr('pcc_gc_free_watch')"


class Unsupported(Exception):
    def __init__(self, node, what):
        super().__init__(f"line {getattr(node, 'lineno', 0)}: {what}: {ast.unparse(node)}")


def test(node):
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
        return "(" + " and ".join(map(test, node.values)) + ")"
    text = ast.unparse(node)
    if text not in ASKS:
        raise Unsupported(node, "a question")
    return f"({ASKS[text]})"


def ends(body):
    return bool(body) and isinstance(body[-1], ast.Return)


def tree(body, answers, rest=None):
    """``body`` as a term over ``s``. ``rest`` names what follows the last statement."""
    if not body:
        if rest is None and answers:
            raise ValueError("the end of a function that answers")
        return rest or "s"
    first, after = body[0], body[1:]
    text = ast.unparse(first)
    if isinstance(first, ast.Return):
        if not answers:
            return "s"
        return {"return 0": "Both(False, s)", "return 1": "Both(True, s)"}[text]
    if isinstance(first, ast.If) and not first.orelse:
        condition = ast.unparse(first.test)
        if condition in SKIPPED:
            return tree(after, answers, rest)
        if condition in TRIES:
            if not ends(first.body) and not first.body:
                raise Unsupported(first, "a branch")
            step, done = TRIES[condition]
            inner = tree(first.body if ends(first.body) else first.body + after, answers, rest)
            outer = tree(after, answers, rest)
            yes, no = (inner, outer) if done else (outer, inner)
            return f"tried({step}, lambda s: {yes}, lambda s: {no})"
        if ast.unparse(first.body[0]) == EVIDENCE:
            return f"then(r.record(s) if {test(first.test)} else s, lambda s: {tree(after, answers, rest)})"
        inner = tree(first.body if ends(first.body) else first.body + after, answers, rest)
        return f"({inner} if {test(first.test)} else {tree(after, answers, rest)})"
    if isinstance(first, ast.Expr) and text in ACTS:
        return f"then({ACTS[text]}, lambda s: {tree(after, answers, rest)})"
    raise Unsupported(first, "a statement")


def function(root, name, wanted):
    with open(os.path.join(root, name), encoding="utf-8") as handle:
        module = ast.parse(handle.read(), name)
    for item in module.body:
        if isinstance(item, ast.FunctionDef) and wanted in (
            item.name, *(call.args[0].value for call in item.decorator_list if isinstance(call, ast.Call))
        ):
            return [
                statement for statement in item.body
                if not (isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant))
                and ast.unparse(statement) not in ("backend: int = 0", "lease_node = null()", *ALONE)
            ]
    raise ValueError(f"{name} has no {wanted}")


def upto(body, condition):
    """The statements up to the branch on ``condition``."""
    for index, item in enumerate(body):
        if isinstance(item, ast.If) and ast.unparse(item.test) == condition:
            return body[:index + 1]
    raise ValueError(f"no branch on {condition}")


HEADER = '''"""How a dead instance is freed, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_frees``. Do not edit: change
``{backend}`` or ``{classes}`` and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data, Fn, Type


class Steps[S: Type](Data):
    """The questions and the steps of the runtime for one dead object."""


@dataclass(frozen=True)
class Parts[S: Type](Steps[S]):
    watched: Fn[S, Bool]
    """Some free watch was used since the program began."""
    plain: Fn[S, Bool]
    """The count is zero and nothing is recorded for the object."""
    noted: Fn[S, Bool]
    """This thread's last note was for the object."""
    record: Fn[S, S]
    """Leave the evidence that a free watch asks for."""
    untrack: Fn[S, S]
    retire: Fn[S, And[Bool, S]]
    """Turn the storage from live to free. The answer is False when it was not live."""
    unregister: Fn[S, And[Bool, S]]
    release: Fn[S, S]
    note_by_index: Fn[S, S]
    """The rest of ``pcc_gc_note_object_freeing``."""
    free_by_index: Fn[S, S]
    """The rest of ``pcc_gc_free_object_memory``."""


def then[S: Type, A: Type](s: S, rest: Fn[S, A]) -> A:
    return rest(s)


def tried[S: Type, A: Type](out: And[Bool, S], yes: Fn[S, A], no: Fn[S, A]) -> A:
    match out:
        case Both(done, s):
            return yes(s) if done else no(s)


def free_dead_instance[S: Type](r: Steps[S], s: S) -> And[Bool, S]:
    return {fast}


def note_object_freeing[S: Type](r: Steps[S], s: S) -> S:
    return {note}


def free_object_memory[S: Type](r: Steps[S], s: S) -> S:
    return {free}


def end_of_dealloc[S: Type](r: Steps[S], s: S) -> S:
    return {tail}
'''


def translate(root=RUNTIME):
    plain = "_gc0_terminal_free_has_no_metadata(o) != 0"
    quiet = "load_i32(global_addr('pcc_gc_free_watch_used'), 0) == 0 and " + plain
    dealloc = function(root, CLASSES, "py_instance_dealloc")
    start = next(index for index, item in enumerate(dealloc) if "pcc_gc_free_dead_instance" in ast.unparse(item))
    return HEADER.format(
        backend=BACKEND, classes=CLASSES,
        fast=tree(function(root, BACKEND, "pcc_gc_free_dead_instance"), True),
        note=tree(upto(function(root, BACKEND, "pcc_gc_note_object_freeing"), quiet), False, "r.note_by_index(s)"),
        free=tree(upto(function(root, BACKEND, "pcc_gc_free_object_memory"), plain), False, "r.free_by_index(s)"),
        tail=tree(dealloc[start:], False),
    )


if __name__ == "__main__":
    sys.stdout.write(translate())
