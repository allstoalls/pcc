"""Read the sieve before a young collection's verdict from the runtime.

``python -m pcc.proof.extract_young_sieve`` reads
``pcc/runtime/py/freestanding_gc_young_sieve.py`` and prints
``pcc/proof/young_sieve_source.py``. A test repeats this.

This translator is trusted. It checks that the functions are the ones below,
word for word, and takes the numbers from the module. What it says about them:

- the objects are numbers, and ``word`` is the word at ``_SIZE_WORD`` of each;
- ``flags`` holds for an address that is a live cell with the flags that
  ``_gather`` asks for, and what the readonly walk (actual slot or counted reported value) finds is a child without
  them when it is null, a small integer or borrowed (role 3);
- ``size`` is the word that an item keeps, so ``_restore`` writes ``size`` back;
- the loops of ``_rescue`` take the items in turn and empty the stack after
  each. ``rescue`` allows any order and any end, so also theirs.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / "runtime/py/freestanding_gc_young_sieve.py"
WANTED = '''
def _subtract_slot(slot, role: i64, context) -> None:
    if role == 3:
        return
    _subtract_value(pcc_gc_load_ptr(null(), slot), context)


def _subtract_value(child, context) -> None:
    if ptr_is_null(child) != 0 or is_tagged_int(child) != 0:
        return
    if load_i32(child, 12) & load_i64(context, _YOUNG) == 0:
        return
    word: i64 = load_i64(child, _SIZE_WORD)
    if word >= 0:
        return
    store_i64(child, _SIZE_WORD, word - 1)
    if word == _NONE + 1:
        store_i64(context, _LEFT, load_i64(context, _LEFT) + 1)


def _rescue_slot(slot, role: i64, context) -> None:
    if role == 3:
        return
    _rescue_value(pcc_gc_load_ptr(null(), slot), context)


def _rescue_value(child, context) -> None:
    if ptr_is_null(child) != 0 or is_tagged_int(child) != 0:
        return
    if load_i32(child, 12) & load_i64(context, _YOUNG) == 0:
        return
    word: i64 = load_i64(child, _SIZE_WORD)
    if word > _NONE:
        return
    store_i64(child, _SIZE_WORD, _SAVED)
    store_i64(context, _LEFT, load_i64(context, _LEFT) - 1)
    stacked: i64 = load_i64(context, _STACKED)
    store_ptr(load_ptr(context, _STACK), stacked * 8, child)
    store_i64(context, _STACKED, stacked + 1)


def _restore(items, count: i64) -> None:
    index: i64 = 0
    while index < count:
        item = ptr_add(items, index * _ITEM_BYTES)
        store_i64(load_ptr(item, 0), _SIZE_WORD, load_i64(item, 8))
        index = index + 1


def _gather(addresses, used: i64, rejoin: i64, items, context) -> i64:
    young: i64 = load_i64(context, _YOUNG)
    count: i64 = load_i64(context, _COUNT)
    index: i64 = 0
    while index < used:
        obj = load_ptr(addresses, index * 8)
        index = index + 1
        if pcc_gc_granule_is_object_start(obj) != 1:
            if pcc_gc_managed_pointer_index_contains(obj) != 0:
                store_i64(context, _COUNT, count)
                return 0
            continue
        flags: i64 = load_i32(obj, 12)
        if flags & _TRACKED == 0 or (rejoin == 0 and flags & young == 0):
            continue
        size: i64 = load_i64(obj, _SIZE_WORD)
        if size < 0:
            continue
        if rejoin != 0:
            store_i32(obj, 12, flags | young)
        item = ptr_add(items, count * _ITEM_BYTES)
        store_ptr(item, 0, obj)
        store_i64(item, 8, size)
        references: i64 = load_i64(obj, 0)
        if references <= 0 or references > _MANY:
            references = _MANY
        store_i64(obj, _SIZE_WORD, _NONE + references)
        count = count + 1
    store_i64(context, _COUNT, count)
    return 1


def _subtract(items, count: i64, context) -> None:
    visitor = function_addr('pcc_gc_sieve_subtract_slot')
    value_visitor = function_addr('pcc_gc_sieve_subtract_value')
    index: i64 = 0
    while index < count:
        pcc_gc_visit_object_readonly_edges(load_ptr(items, index * _ITEM_BYTES), visitor, value_visitor, context)
        index = index + 1


def _rescue(items, count: i64, context) -> None:
    visitor = function_addr('pcc_gc_sieve_rescue_slot')
    value_visitor = function_addr('pcc_gc_sieve_rescue_value')
    index: i64 = 0
    while index < count and load_i64(context, _LEFT) > 0:
        obj = load_ptr(items, index * _ITEM_BYTES)
        outside: i64 = load_i64(obj, _SIZE_WORD) - _NONE
        if outside > 0 and outside <= _MANY:
            pcc_gc_visit_object_readonly_edges(obj, visitor, value_visitor, context)
            stacked: i64 = load_i64(context, _STACKED)
            while stacked > 0:
                store_i64(context, _STACKED, stacked - 1)
                pcc_gc_visit_object_readonly_edges(load_ptr(load_ptr(context, _STACK), (stacked - 1) * 8), visitor, value_visitor, context)
                stacked = load_i64(context, _STACKED)
        index = index + 1


def _view(items, count: i64, left: i64, stack) -> i64:
    if left == 0:
        _restore(items, count)
        return 0
    unsaved: i64 = 0
    index: i64 = 0
    while index < count:
        item = ptr_add(items, index * _ITEM_BYTES)
        obj = load_ptr(item, 0)
        if load_i64(obj, _SIZE_WORD) <= _NONE:
            store_ptr(stack, unsaved * 8, obj)
            unsaved = unsaved + 1
            store_ptr(item, 0, null())
        store_i64(obj, _SIZE_WORD, load_i64(item, 8))
        index = index + 1
    index = 0
    while index < unsaved:
        if pcc_gc_materialize_one(load_ptr(stack, index * 8)) < 0:
            return -1
        index = index + 1
    return unsaved
'''


class Unsupported(ValueError):
    pass


def without_doc(function: ast.FunctionDef) -> str:
    body = function.body
    if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    return ast.dump(function.args) + "\n".join(ast.dump(node) for node in body)


def number(tree: ast.Module, name: str) -> int:
    found = [node.value for node in tree.body if isinstance(node, ast.AnnAssign) and ast.unparse(node.target) == name]
    if len(found) != 1:
        raise Unsupported(name)
    return ast.literal_eval(found[0])


def translate(text: str | None = None) -> str:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8") if text is None else text)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for wanted in ast.parse(WANTED).body:
        if wanted.name not in functions or without_doc(functions[wanted.name]) != without_doc(wanted):
            raise Unsupported(wanted.name)
    none, many, saved = number(tree, "_NONE"), number(tree, "_MANY"), number(tree, "_SAVED")
    return TEXT.format(NONE=none, LAST=none + 1, MOST=none + many, MANY=many, SAVED=saved)


TEXT = '''"""The sieve before a young collection's verdict, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_young_sieve``. Do not edit: change
``freestanding_gc_young_sieve.py`` and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Fn, Int, Nat


class State(Data):
    """What the sieve works with."""


@dataclass(frozen=True)
class Sieve(State):
    """The size words, how many objects of the view have no reference from
    outside, and the rescued objects that are still to look into."""

    word: Fn[Nat, Int]
    left: Int
    stack: list[Nat]


def put(word: Fn[Nat, Int], place: Nat, value: Int) -> Fn[Nat, Int]:
    return lambda other: value if other == place else word(other)


def outside(references: Int) -> Int:
    """The size word of an object that joins the view."""
    return {NONE} + (references if 0 < references and references <= {MANY} else {MANY})


def takes(word: Fn[Nat, Int], flags: Fn[Nat, Bool], address: Nat) -> Bool:
    """Whether ``_gather`` takes this address: a live object with the flags, seen for the first time."""
    return flags(address) and not (word(address) < 0)


def gathered(flags: Fn[Nat, Bool], references: Fn[Nat, Int], addresses: list[Nat], word: Fn[Nat, Int]) -> Fn[Nat, Int]:
    """The size words after ``_gather``."""
    match addresses:
        case []:
            return word
        case [address, *rest]:
            return gathered(flags, references, rest, put(word, address, outside(references(address))) if takes(word, flags, address) else word)


def items(flags: Fn[Nat, Bool], references: Fn[Nat, Int], addresses: list[Nat], word: Fn[Nat, Int]) -> list[Nat]:
    """The objects of the view, in the order in which it finds them."""
    match addresses:
        case []:
            return []
        case [address, *rest]:
            return ([address, *items(flags, references, rest, put(word, address, outside(references(address))))] if takes(word, flags, address)
                    else items(flags, references, rest, word))


def less(flags: Fn[Nat, Bool], state: State, child: Nat) -> State:
    """``_subtract_slot``: a reference from inside to ``child``."""
    match state:
        case Sieve(word, left, stack):
            return (Sieve(put(word, child, word(child) - 1), left + 1 if word(child) == {LAST} else left, stack)
                    if flags(child) and word(child) < 0 else state)


def rescued(flags: Fn[Nat, Bool], state: State, child: Nat) -> State:
    """``_rescue_slot``: ``child`` has a referrer that stays."""
    match state:
        case Sieve(word, left, stack):
            return (Sieve(put(word, child, {SAVED}), left - 1, [child, *stack])
                    if flags(child) and word(child) <= {NONE} else state)


def passed(flags: Fn[Nat, Bool], state: State, children: list[Nat]) -> State:
    """``_subtract_slot`` for each of these slots."""
    match children:
        case []:
            return state
        case [child, *rest]:
            return passed(flags, less(flags, state, child), rest)


def subtracted(flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], view: list[Nat], state: State) -> State:
    """``_subtract``."""
    match view:
        case []:
            return state
        case [address, *rest]:
            return subtracted(flags, slots, rest, passed(flags, state, slots(address)))


def looked(flags: Fn[Nat, Bool], state: State, children: list[Nat]) -> State:
    """``_rescue_slot`` for each of these slots."""
    match children:
        case []:
            return state
        case [child, *rest]:
            return looked(flags, rescued(flags, state, child), rest)


class Turn(Data):
    """What a round of the loops in ``_rescue`` looks into."""


@dataclass(frozen=True)
class Item(Turn):
    """An object of the view on its own turn."""

    address: Nat


@dataclass(frozen=True)
class Top(Turn):
    """The rescued object on top of the stack."""


def seeds(word: Int) -> Bool:
    """Whether ``_rescue`` looks into an object on its own turn."""
    return {NONE} < word and word <= {MOST}


def popped(state: State) -> State:
    match state:
        case Sieve(word, left, [_, *rest]):
            return Sieve(word, left, rest)
        case Sieve(_, _, []):
            return state


def turned(flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], state: State, turn: Turn) -> State:
    match state, turn:
        case (Sieve(word, _, _), Item(address)):
            return looked(flags, state, slots(address)) if seeds(word(address)) else state
        case (Sieve(_, _, [address, *_]), Top()):
            return looked(flags, popped(state), slots(address))
        case (Sieve(_, _, []), Top()):
            return state


def rescue(flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], state: State, order: list[Turn]) -> State:
    """``_rescue``, whichever turns it takes and wherever it stops."""
    match order:
        case []:
            return state
        case [turn, *rest]:
            return rescue(flags, slots, turned(flags, slots, state, turn), rest)


def low(word: Int) -> Bool:
    """Whether ``_view`` takes an object for one that nothing rescued."""
    return word <= {NONE}


def unsaved(view: list[Nat], state: State) -> list[Nat]:
    """The objects that ``_view`` gives a node to."""
    match state:
        case Sieve(word, left, _):
            return [] if left == 0 else [address for address in view if low(word(address))]


def restored(size: Fn[Nat, Int], view: list[Nat], word: Fn[Nat, Int]) -> Fn[Nat, Int]:
    """The size words after ``_restore`` or ``_view``; ``size`` has what the items kept."""
    match view:
        case []:
            return word
        case [address, *rest]:
            return restored(size, rest, put(word, address, size(address)))
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
