"""Read ``gc.freeze()`` and ``gc.unfreeze()`` from the runtime.

``python -m pcc.proof.extract_permanent_generation`` reads
``pcc/runtime/py/freestanding_gc_permanent.py`` and prints
``pcc/proof/permanent_generation_source.py``. A test repeats this.

This translator is trusted. It checks that the functions are the ones below,
word for word, and takes the masks from the calls of ``_each``. What it says
about them:

- the walks of the allocator and of the index outside it give every object that
  has the flags once, and no other: a first change takes the asked flag away,
  so an object that both know is met once;
- ``apart`` holds for the task objects and those of a C extension;
- nobody else reads or writes a flag meanwhile, because the world is stopped,
  and no collection has a node then.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / "runtime/py/freestanding_gc_permanent.py"
WANTED = '''
def _enter() -> i64:
    owned: i64 = 0
    if pcc_thread_owns_stopped_world() == 0:
        while pcc_stop_the_world() != 0:
            pcc_thread_safepoint()
        owned = 1
    pcc_gc_default_table_lock()
    return owned


def _leave(owned: i64) -> None:
    pcc_gc_default_table_unlock()
    if owned != 0:
        pcc_resume_world()


def _each(held: i64, kept_out: i64, taken: i64, given: i64) -> i64:
    batch = stack_alloc(_BATCH_BYTES)
    cursor = stack_alloc(32)
    count: i64 = 0
    source: i64 = 0
    while source < 2:
        store_i64(cursor, 0, 0)
        store_i64(cursor, 8, 0)
        store_i64(cursor, 16, 0)
        store_i64(cursor, 24, 0)
        over: i64 = 24 if source == 0 else 16
        while load_i64(cursor, over) == 0:
            found: i64 = 0
            if source == 0:
                found = pcc_allocator_object_cells_enumerate_slice(batch, _BATCH, held, kept_out, cursor, _BUDGET)
            else:
                found = pcc_gc_managed_pointer_index_enumerate_slice(batch, _BATCH, held, kept_out, cursor, _BUDGET)
            index: i64 = 0
            while index < found:
                obj = load_ptr(batch, index * 8)
                index = index + 1
                tag: i64 = load_i32(obj, 8)
                if tag == abi_constant('object.type.continuation') or tag == abi_constant('object.type.virtual_thread') or tag == abi_constant('object.type.vthread_channel') or (pcc_capi_is_cext_type_tag(tag) != 0):
                    continue
                store_i32(obj, 12, load_i32(obj, 12) & ~taken | given)
                count = count + 1
        source = source + 1
    return count


def _change(freeze: i64) -> None:
    pcc_gc_fix_backend()
    if atomic_load_i32(global_addr('pcc_gc_tracking_flag_mode'), 0, 'acquire') == 0:
        return
    owned: i64 = _enter()
    if atomic_load_i32(global_addr('pcc_gc_tracking_materialized'), 0, 'acquire') == 0:
        if atomic_load_i32(global_addr('pcc_gc_full_phase'), 0, 'acquire') != 0:
            pcc_gc_backend0_full_abort()
        pcc_gc_tracked_count_flush()
        moved: i64 = 0
        if freeze != 0:
            young: i64 = atomic_load_i32(global_addr('pcc_gc_tracking_young_bit'), 0, 'acquire')
            moved = -_each(_TRACKED, _DEALLOCATING, _TRACKED | young, _PERMANENT)
        else:
            _each(_PERMANENT | _TRACKED, _DEALLOCATING, _PERMANENT, 0)
            moved = _each(_PERMANENT, _DEALLOCATING, _PERMANENT, _TRACKED)
        tracked: i64 = atomic_rmw_i32('add', global_addr('py_gc_tracked_count'), 0, moved, 'acq_rel') + moved
        atomic_store_i64(global_addr('pcc_gc_tracked_after_collect'), 0, tracked, 'relaxed')
        atomic_store_i64(global_addr('pcc_gc_tracked_full_base'), 0, tracked, 'relaxed')
    _leave(owned)


def py_gc_freeze() -> None:
    _change(1)


def py_gc_unfreeze() -> None:
    _change(0)
'''

#: The names of the flags, in the order of the fields of ``Marks``.
NAMES = ("_TRACKED", "_PERMANENT", "young", "_DEALLOCATING")


class Unsupported(ValueError):
    pass


def without_doc(function: ast.FunctionDef) -> str:
    body = function.body
    if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    return ast.dump(function.args) + "\n".join(ast.dump(node) for node in body)


def mask(node: ast.expr) -> str:
    """A mask as a ``Marks``: a union of the names, or 0."""
    names = set()
    if ast.unparse(node) != "0":
        for name in ast.unparse(node).split(" | "):
            if name not in NAMES:
                raise Unsupported(ast.unparse(node))
            names.add(name)
    return "Marks(" + ", ".join(str(name in names) for name in NAMES) + ")"


def translate(text: str | None = None) -> str:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8") if text is None else text)
    found = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for wanted in ast.parse(WANTED).body:
        if wanted.name not in found or without_doc(found[wanted.name]) != without_doc(wanted):
            raise Unsupported(wanted.name)
    numbers = {ast.unparse(node.target): node.value for node in tree.body if isinstance(node, ast.AnnAssign)}
    values = [ast.literal_eval(numbers[name]) for name in NAMES if name in numbers]
    if len(values) != 3 or len(set(values)) != 3 or any(value <= 0 or value & value - 1 for value in values):
        raise Unsupported("the flags are not three single bits")
    calls = [call for call in ast.walk(found["_change"]) if isinstance(call, ast.Call) and ast.unparse(call.func) == "_each"]
    walks = [[mask(argument) for argument in call.args] for call in sorted(calls, key=lambda call: call.lineno)]
    if len(walks) != 3:
        raise Unsupported("_each")
    freeze, settle, thaw = walks
    text = TEXT
    for name, walk in (("FREEZE", freeze), ("SETTLE", settle), ("THAW", thaw)):
        text = text.replace(name + "_ASKS", ", ".join(walk[:2])).replace(name, ", ".join(walk))
    return text


TEXT = '''"""What ``gc.freeze()`` and ``gc.unfreeze()`` do to an object, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_permanent_generation``. Do not edit:
change ``freestanding_gc_permanent.py`` and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Nat


class Flags(Data):
    """Flags of an object's header."""


@dataclass(frozen=True)
class Marks(Flags):
    """The ones that matter here, of an object or in a mask."""

    tracked: Bool
    permanent: Bool
    young: Bool
    dying: Bool


def met(held: Flags, kept_out: Flags, apart: Bool, flags: Flags) -> Bool:
    """Whether ``_each`` changes an object: it has all flags of ``held`` and none of ``kept_out``."""
    match held:
        case Marks(a, b, c, d):
            match kept_out:
                case Marks(e, f, g, h):
                    match flags:
                        case Marks(tracked, permanent, young, dying):
                            return (((not a or tracked) and (not b or permanent) and (not c or young) and (not d or dying))
                                    and not ((e and tracked) or (f and permanent) or (g and young) or (h and dying)) and not apart)


def changed(taken: Flags, given: Flags, flags: Flags) -> Flags:
    """``(flags & ~taken) | given``."""
    match taken:
        case Marks(a, b, c, d):
            match given:
                case Marks(e, f, g, h):
                    match flags:
                        case Marks(tracked, permanent, young, dying):
                            return Marks(e or (not a and tracked), f or (not b and permanent), g or (not c and young), h or (not d and dying))


def each(held: Flags, kept_out: Flags, taken: Flags, given: Flags, apart: Bool, flags: Flags) -> Flags:
    """An object's flags after ``_each``."""
    return changed(taken, given, flags) if met(held, kept_out, apart, flags) else flags


def frozen(apart: Bool, flags: Flags) -> Flags:
    """An object after ``gc.freeze()``."""
    return each(FREEZE, apart, flags)


def moved(apart: Bool, flags: Flags) -> Nat:
    """What it takes off the count of tracked objects."""
    return 1 if met(FREEZE_ASKS, apart, flags) else 0


def settled(apart: Bool, flags: Flags) -> Flags:
    """The first walk of ``gc.unfreeze()``: what is tracked again anyway."""
    return each(SETTLE, apart, flags)


def thawed(apart: Bool, flags: Flags) -> Flags:
    """An object after ``gc.unfreeze()``."""
    return each(THAW, apart, settled(apart, flags))


def returned(apart: Bool, flags: Flags) -> Nat:
    """What it adds to the count of tracked objects."""
    return 1 if met(THAW_ASKS, apart, settled(apart, flags)) else 0
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
