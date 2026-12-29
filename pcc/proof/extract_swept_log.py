"""Read what a thread drops from its young log.

``python -m pcc.proof.extract_swept_log`` reads ``_young_log_sweep`` of
``pcc/runtime/py/freestanding_gc_tracking.py`` and prints
``pcc/proof/swept_log_source.py``. A test repeats this.

This translator is trusted. It checks that the function is the one below, word
for word. The chain of chunks is one log to it: the loop reads the chunks from
the first on, each up to its count, and a chunk before the last used one is
full, so the entry that it reads next is the next of the log. It goes on
writing in the next chunk exactly when one is full. It also checks that only
``_young_log_note`` asks for this, while no other thread runs.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / "runtime/py/freestanding_gc_tracking.py"
WANTED = '''
def _young_log_sweep(first: c_ptr) -> i64:
    young: i64 = atomic_load_i32(global_addr('pcc_gc_tracking_young_bit'), 0, 'acquire')
    wanted: i64 = _TRACKED | young
    entries: i64 = 0
    stay: i64 = 0
    target = first
    kept: i64 = 0
    chunk = first
    while ptr_is_null(chunk) == 0:
        used: i64 = load_i64(chunk, _YOUNG_CHUNK_USED)
        entries = entries + used
        index: i64 = 0
        while index < used:
            obj = load_ptr(chunk, _YOUNG_CHUNK_ITEMS + index * 8)
            index = index + 1
            if _pcc_gc_granule_is_object_start(obj) == 1:
                if load_i32(obj, 12) & wanted != wanted:
                    continue
            elif ptr_is_null(pcc_allocator_granule_object_slot(obj)) == 0:
                continue
            if kept == _YOUNG_CHUNK_CAPACITY:
                store_i64(target, _YOUNG_CHUNK_USED, kept)
                target = load_ptr(target, _YOUNG_CHUNK_OWNER_NEXT)
                kept = 0
            store_ptr(target, _YOUNG_CHUNK_ITEMS + kept * 8, obj)
            kept = kept + 1
            stay = stay + 1
        chunk = load_ptr(chunk, _YOUNG_CHUNK_OWNER_NEXT)
    store_i64(target, _YOUNG_CHUNK_USED, kept)
    store_ptr(first, _YOUNG_CHUNK_OWNER_CURRENT, target)
    chunk = load_ptr(target, _YOUNG_CHUNK_OWNER_NEXT)
    while ptr_is_null(chunk) == 0:
        store_i64(chunk, _YOUNG_CHUNK_USED, 0)
        chunk = load_ptr(chunk, _YOUNG_CHUNK_OWNER_NEXT)
    return 1 if stay * 2 <= entries else 0
'''

#: When it is asked: so no other thread frees the memory that it looks at.
ASKED = ("ptr_is_null(first) == 0 and load_i32(global_addr('pcc_counts_alone'), 0) != 0 and "
         "(atomic_load_i32(global_addr('pcc_gc_young_log_lost'), 0, 'acquire') == 0) and "
         "(_young_log_sweep(first) != 0)")


class Unsupported(ValueError):
    pass


def without_doc(function: ast.FunctionDef) -> str:
    body = function.body
    if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    return ast.dump(function.args) + "\n".join(ast.dump(node) for node in body)


def translate(text: str | None = None) -> str:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8") if text is None else text)
    (wanted,) = ast.parse(WANTED).body
    found = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == wanted.name]
    if len(found) != 1 or without_doc(found[0]) != without_doc(wanted):
        raise Unsupported(wanted.name)
    asked = [(function.name, ast.unparse(node.test)) for function in tree.body if isinstance(function, ast.FunctionDef)
             for node in ast.walk(function) if isinstance(node, ast.If) and wanted.name in ast.unparse(node.test)]
    if asked != [("_young_log_note", ASKED)] or ast.unparse(tree).count(wanted.name + "(") != 2:
        raise Unsupported("its caller")
    capacity = [node.value for node in tree.body if isinstance(node, ast.AnnAssign) and ast.unparse(node.target) == "_YOUNG_CHUNK_CAPACITY"]
    if len(capacity) != 1:
        raise Unsupported("_YOUNG_CHUNK_CAPACITY")
    return TEXT.format(CAPACITY=ast.literal_eval(capacity[0]))


TEXT = '''"""What a thread drops from its young log, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_swept_log``. Do not edit: change
``freestanding_gc_tracking.py`` and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def dropped(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], address: Nat) -> Bool:
    """Whether ``_young_log_sweep`` leaves an entry out: ``living`` is a cell
    with an object, ``wanted`` one whose object is tracked and young, and
    ``cell`` any cell."""
    return not wanted(address) if living(address) else cell(address)


def write(log: Fn[Nat, Nat], place: Nat, address: Nat) -> Fn[Nat, Nat]:
    return lambda other: address if other == place else log(other)


def swept(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], place: Nat, kept: Nat, left: Nat) -> Fn[Nat, Nat]:
    """The log after its last ``left`` entries, from ``place`` on, are looked
    at, when ``kept`` of those before stay. Entry ``n`` stands in chunk
    ``n // {CAPACITY}`` of the chain at ``n % {CAPACITY}``."""
    match left:
        case 0:
            return log
        case _:
            return (swept(living, wanted, cell, log, place + 1, kept, left - 1) if dropped(living, wanted, cell, log(place)) else
                    swept(living, wanted, cell, write(log, kept, log(place)), place + 1, kept + 1, left - 1))


def staying(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], place: Nat, kept: Nat, left: Nat) -> Nat:
    """How many entries the log has then."""
    match left:
        case 0:
            return kept
        case _:
            return (staying(living, wanted, cell, log, place + 1, kept, left - 1) if dropped(living, wanted, cell, log(place)) else
                    staying(living, wanted, cell, write(log, kept, log(place)), place + 1, kept + 1, left - 1))
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
