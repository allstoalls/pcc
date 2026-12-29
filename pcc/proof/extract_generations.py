"""Read when the automatic collections look at which generation.

``python -m pcc.proof.extract_generations`` reads ``_gc_generation_due`` of
``py_obj.py`` and what ``freestanding_gc_tracking.py``,
``freestanding_gc_young_sieve.py`` and
``freestanding_gc_backend0_incremental.py`` do with the middle generation, and
prints ``pcc/proof/generations_source.py``. A test repeats this.

This translator is trusted. It writes ``due`` from the statements of the
runtime. The other functions must have the statements below, and the counters
and the blocks may be written where ``WRITES`` says and nowhere else. The
addresses that a list of blocks holds are one list, the newest first. The sieve
notes and takes the same objects as the steps without it: what it gathers from
the blocks is what ``_middle_rejoin`` would make young, or it changes nothing.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.ways import RUNTIME, Unsupported, functions_of, statements

OBJECTS, TRACKING, FULL = "py_obj.py", "freestanding_gc_tracking.py", "freestanding_gc_backend0_incremental.py"
SIEVE = "freestanding_gc_young_sieve.py"
WHOLE = {
    "_middle_note": """
block = global_load_ptr("pcc_gc_middle_blocks")
used: i64 = 0
if ptr_is_null(block) == 0:
    used = load_i64(block, _HANDOVER_COUNT)
if ptr_is_null(block) != 0 or used >= _MIDDLE_BLOCK_CAPACITY:
    fresh = malloc(_MIDDLE_BLOCK_BYTES)
    if ptr_is_null(fresh) != 0:
        return
    store_ptr(fresh, _HANDOVER_NEXT, block)
    global_store_ptr("pcc_gc_middle_blocks", fresh)
    block = fresh
    used = 0
store_ptr(block, _HANDOVER_ITEMS + used * 8, obj)
store_i64(block, _HANDOVER_COUNT, used + 1)
""",
    "pcc_gc_middle_drop": """
block = global_load_ptr("pcc_gc_middle_blocks")
global_store_ptr("pcc_gc_middle_blocks", null())
while ptr_is_null(block) == 0:
    following = load_ptr(block, _HANDOVER_NEXT)
    free(block)
    block = following
""",
    "_middle_rejoin": """
total: i64 = 0
block = global_load_ptr("pcc_gc_middle_blocks")
global_store_ptr("pcc_gc_middle_blocks", null())
while ptr_is_null(block) == 0:
    used: i64 = load_i64(block, _HANDOVER_COUNT)
    index: i64 = 0
    while index < used:
        obj = load_ptr(block, _HANDOVER_ITEMS + index * 8)
        live: i64 = 0
        if _pcc_gc_granule_is_object_start(obj) == 1:
            live = 1
        elif _pcc_gc_managed_pointer_index_contains(obj) != 0:
            live = 1
        if live != 0 and (load_i32(obj, 12) & _TRACKED) != 0:
            atomic_rmw_i32("or", obj, 12, young, "acq_rel")
            if build_view != 0 and total >= 0:
                inserted: i64 = _materialize_one(obj)
                if inserted < 0:
                    atomic_store_i32(global_addr("pcc_gc_young_log_lost"), 0, 1, "release")
                    total = -1
                else:
                    total = total + inserted
        index = index + 1
    following = load_ptr(block, _HANDOVER_NEXT)
    free(block)
    block = following
return total
""",
    "_young_kept_in_middle": """
if atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0:
    return 0
return 1 if load_i32(global_addr("pcc_gc_backend0_young_request"), 0) == 1 else 0
""",
}
#: The numbers that ``_gc_generation_due`` compares, by the expressions that read them.
READ = {
    "young_runs": "young_runs",
    "middle_runs": "middle_runs",
    "pending": "pending",
    "after_full // 4": "quarter",
    'atomic_load_i32(global_addr("py_gc_threshold1"), 0, "acquire")': "threshold1",
    'atomic_load_i32(global_addr("py_gc_threshold2"), 0, "acquire")': "threshold2",
}
ORDER = {ast.Gt: "{1} < {0}", ast.GtE: "{1} <= {0}"}
#: Where a survivor is noted, a middle collection takes the notes, and a full one drops them.
KEEPS = """
if commit_ages != 0 and load_i32(global_addr("pcc_gc_tracking_young_view"), 0) != 0:
    middle = _young_kept_in_middle()
"""
NOTES = """
if ptr_is_null(obj) == 0:
    py_gc_index_remove(obj)
    if commit_ages != 0 and young != 0:
        atomic_rmw_i32("and", obj, 12, ~young, "acq_rel")
        if middle != 0:
            _middle_note(obj)
"""
TAKES = """
if (required != _TRACKED and load_i32(global_addr("pcc_gc_backend0_young_request"), 0) == 2
        and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") == 0):
    middle = 1
"""
SIEVES = """
sieved: i64 = pcc_gc_young_sieve(middle, _young_kept_in_middle())
"""
SIEVE_TAKES = """
while in_cells != 0 and ptr_is_null(blocks) == 0:
    in_cells = _gather(ptr_add(blocks, _BLOCK_ITEMS), load_i64(blocks, _BLOCK_COUNT), 1, items, context)
    blocks = load_ptr(blocks, 0)
"""
SIEVE_KEEPS = """
if nodes >= 0:
    if rejoin != 0:
        pcc_gc_middle_drop()
    _keep(items, count, young, middle)
"""
SIEVE_NOTES = """
if ptr_is_null(obj) == 0:
    store_i32(obj, 12, load_i32(obj, 12) & ~young)
    if middle != 0:
        pcc_gc_middle_note(obj)
"""
PENDING = """
base: int = atomic_load_i64(global_addr("pcc_gc_tracked_full_base"), 0, "relaxed")
if tracked < base:
    atomic_store_i64(global_addr("pcc_gc_tracked_full_base"), 0, tracked, "relaxed")
    return 0
return tracked - base
"""
STARTS = """
atomic_store_i32(global_addr("pcc_gc_full_phase"), 0, _PHASE_BUILD, "release")
pcc_gc_middle_drop()
"""
#: The statements that name one of the three words, by function.
WRITES = {
    (TRACKING, "_middle_note"), (TRACKING, "pcc_gc_middle_drop"), (TRACKING, "_middle_rejoin"),
    (OBJECTS, "_gc_maybe_auto_collect"), (SIEVE, "pcc_gc_young_sieve"),
}
WORDS = ("pcc_gc_middle_blocks", "pcc_gc_backend0_middle_collections")


def normal(text):
    return [ast.unparse(node) for node in ast.parse(text).body]


READ = {normal(text)[0]: name for text, name in READ.items()}


def number(node):
    text = ast.unparse(node)
    if text not in READ:
        raise Unsupported(text)
    return READ[text]


def question(node):
    match node:
        case ast.BoolOp(op=ast.And(), values=values):
            return " and ".join(question(value) for value in values)
        case ast.Compare(left=left, ops=[op], comparators=[right]) if type(op) in ORDER:
            return ORDER[type(op)].format(number(left), number(right))
    raise Unsupported(ast.unparse(node))


def chosen(body):
    match body:
        case [ast.Return(value=ast.Constant(value=int() as generation))]:
            return str(generation)
        case [ast.If(test=test, body=[ast.Return(value=ast.Constant(value=int() as generation))], orelse=[]), *rest]:
            return f"{generation} if {question(test)} else ({chosen(rest)})"
    raise Unsupported("_gc_generation_due")


def has(functions, name, wanted):
    """The statements stand in the function, one after the other."""
    wanted = normal(wanted)
    for node in ast.walk(functions[name]):
        body = [ast.unparse(item) for item in getattr(node, "body", []) if isinstance(item, ast.stmt)]
        if any(body[at:at + len(wanted)] == wanted for at in range(len(body))):
            return
    raise Unsupported(name)


def translate(root=RUNTIME):
    objects, tracking, full, sieve = (functions_of(root, name) for name in (OBJECTS, TRACKING, FULL, SIEVE))
    for name, text in WHOLE.items():
        if [ast.unparse(node) for node in statements(tracking[name])] != normal(text):
            raise Unsupported(name)
    has(tracking, "_release_tracked_view", KEEPS)
    has(tracking, "_release_tracked_view", NOTES)
    has(tracking, "pcc_gc_tracked_materialize", TAKES)
    has(tracking, "pcc_gc_tracked_materialize", SIEVES)
    has(sieve, "pcc_gc_young_sieve", SIEVE_TAKES)
    has(sieve, "pcc_gc_young_sieve", SIEVE_KEEPS)
    has(sieve, "_keep", SIEVE_NOTES)
    has(full, "_start", STARTS)
    if [ast.unparse(node) for node in statements(objects["_gc_full_pending"])] != normal(PENDING):
        raise Unsupported("_gc_full_pending")
    for name in sorted(os.listdir(root)):
        if name.endswith(".py") and name != "freestanding_gc_state.py":
            with open(os.path.join(root, name), encoding="utf-8") as handle:
                text = handle.read()
            if any(word in text for word in WORDS):
                for item in ast.parse(text).body:
                    if any(word in ast.unparse(item) for word in WORDS) and (name, getattr(item, "name", "")) not in WRITES:
                        raise Unsupported(f"{name}: {getattr(item, 'name', 'a statement')} writes the middle generation")
    return TEXT.replace("@@DUE@@", chosen(statements(objects["_gc_generation_due"])))


TEXT = '''"""The generations of the automatic collections, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_generations``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat


def due(young_runs: Int, middle_runs: Int, pending: Int, quarter: Int, threshold1: Int, threshold2: Int) -> Nat:
    """``_gc_generation_due``; ``quarter`` is ``after_full // 4``."""
    return @@DUE@@


def pended(base: Int, tracked: Int) -> Int:
    """``_gc_full_pending``: what has come since the last full collection."""
    return 0 if tracked < base else tracked - base


def based(base: Int, tracked: Int) -> Int:
    """The level that it is counted from afterwards."""
    return tracked if tracked < base else base


class Step(Data):
    """What touches the middle generation, each with the world stopped."""


@dataclass(frozen=True)
class Young(Step):
    """A young collection (request 1) that kept these objects."""

    kept: list[Nat]


@dataclass(frozen=True)
class Middle(Step):
    """A young collection that takes the middle generation in (request 2)."""


@dataclass(frozen=True)
class Begin(Step):
    """A full collection begins."""


@dataclass(frozen=True)
class Finish(Step):
    """It gives its nodes up."""


def running(full: Bool, step: Step) -> Bool:
    """Whether a full collection has nodes after the step: ``pcc_gc_full_phase``."""
    match step:
        case Young(_):
            return full
        case Middle():
            return full
        case Begin():
            return True
        case Finish():
            return False


def noted(full: Bool, middle: list[Nat], step: Step) -> list[Nat]:
    """The addresses in ``pcc_gc_middle_blocks`` after the step."""
    match step:
        case Young(kept):
            return middle if full else append(kept, middle)
        case Middle():
            return middle if full else []
        case Begin():
            return []
        case Finish():
            return middle


def rejoined(cell: Fn[Nat, Bool], large: Fn[Nat, Bool], tracked: Fn[Nat, Bool], middle: list[Nat]) -> list[Nat]:
    """The addresses that ``_middle_rejoin`` makes young and gives a node."""
    match middle:
        case []:
            return []
        case [address, *rest]:
            return ([address, *rejoined(cell, large, tracked, rest)] if (cell(address) or large(address)) and tracked(address)
                    else rejoined(cell, large, tracked, rest))
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
