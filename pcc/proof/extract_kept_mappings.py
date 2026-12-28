"""Read how the allocator keeps freed mappings and hands them out again.

``python -m pcc.proof.extract_kept_mappings`` reads ``_take_kept_mapping``,
``_detach_kept_mappings_locked`` and ``_keep_mapping`` of
``pcc/runtime/py/freestanding_allocator.py`` and prints
``pcc/proof/kept_mappings_source.py``. A test repeats this.

This translator is trusted. It gives a list for the words that link the
mappings of one size, and a truth for "the state word is MAPPING_KEPT". Every
change of both happens with the allocator's lock held, so one after the other.
That a mapping has one size, and so one list, is what its header says; the test
goes through all sizes that there are.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_allocator_side_cell import SOURCE
from pcc.proof.ways import Unsupported

EXPECTED = {
    "_take_kept_mapping": '''
head = _kept_mapping_list(mapping_size)
if atomic_load_i64(head, 0, "relaxed") == 0:
    return null()
pcc_allocator_lock_acquire()
user = load_ptr(head, 0)
if ptr_is_null(user) == 0:
    store_ptr(head, 0, load_ptr(user, 0))
    kept = global_addr("pcc_allocator_kept_bytes")
    store_i64(kept, 0, load_i64(kept, 0) - mapping_size)
    store_i64(user, GRANULE_STATE_OFFSET, MAPPING_USED_AGAIN)
pcc_allocator_lock_release()
return user
''',
    "_detach_kept_mappings_locked": '''
chain = null()
index: i64 = 0
while index < KEPT_CLASSES:
    head = ptr_add(global_addr("pcc_allocator_kept_mappings"), index * 8)
    user = load_ptr(head, 0)
    store_ptr(head, 0, null())
    while ptr_is_null(user) == 0:
        following = load_ptr(user, 0)
        store_ptr(user, 0, chain)
        chain = user
        user = following
    index = index + 1
store_i64(global_addr("pcc_allocator_kept_bytes"), 0, 0)
return chain
''',
    "_keep_mapping": '''
if (mapping_size <= 16384 or _kept_mapping_size(mapping_size) != mapping_size
        or ptr_diff(user, load_ptr(user, GRANULE_BACKING_OFFSET)) != 48
        or load_i32(global_addr("pcc_allocator_double_free_audit"), 0) != 0):
    return 0
kept = global_addr("pcc_allocator_kept_bytes")
chain = null()
pcc_allocator_lock_acquire()
if load_i64(user, GRANULE_STATE_OFFSET) == MAPPING_KEPT:
    # It is in a list and would come there twice. free() has debited it
    # another time, too.
    counter = global_addr("pcc_allocator_double_frees")
    store_i64(counter, 0, load_i64(counter, 0) + 1)
    pcc_allocator_lock_release()
    pcc_allocator_account_allocate(
        load_i64(user, GRANULE_REQUESTED_SIZE_OFFSET), load_i64(user, GRANULE_USABLE_SIZE_OFFSET), 0)
    return 1
if load_i64(kept, 0) + mapping_size > KEPT_BYTES_MOST:
    chain = _detach_kept_mappings_locked()
head = _kept_mapping_list(mapping_size)
store_i64(user, GRANULE_STATE_OFFSET, MAPPING_KEPT)
store_ptr(user, 0, load_ptr(head, 0))
store_ptr(head, 0, user)
store_i64(kept, 0, load_i64(kept, 0) + mapping_size)
pcc_allocator_lock_release()
_unmap_kept_mappings(chain)
return 1
''',
}


def translate(allocator=SOURCE):
    tree = ast.parse(Path(allocator).read_text(encoding="utf-8"))
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for name, text in EXPECTED.items():
        body = functions[name].body
        if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            body = body[1:]
        if [ast.unparse(node) for node in body] != [ast.unparse(node) for node in ast.parse(text).body]:
            raise Unsupported(name)
    numbers = {ast.unparse(node.targets[0]): ast.literal_eval(node.value) for node in tree.body
               if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)}
    states = [numbers[name] for name in ("GC_STATE_FREE", "MAPPING_USED_AGAIN", "MAPPING_KEPT")]
    if len(set(states)) != 3:
        raise Unsupported("the states of a mapping")
    return TEXT.replace("KEPT_BYTES_MOST", str(numbers["KEPT_BYTES_MOST"]))


TEXT = '''"""The lists of the kept mappings and what a mapping's state word says.

Written by ``python -m pcc.proof.extract_kept_mappings``. Do not edit: change
the allocator and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def left(full: Bool, mappings: list[Nat]) -> list[Nat]:
    """What stays of a list: nothing when there is no room for one more."""
    return [] if full else mappings


def lists_with(lists: Fn[Nat, list[Nat]], here: Nat, user: Nat, full: Bool) -> Fn[Nat, list[Nat]]:
    return lambda i: [user, *left(full, lists(i))] if i == here else left(full, lists(i))


def state_with(kept: Fn[Nat, Bool], user: Nat, full: Bool) -> Fn[Nat, Bool]:
    return lambda q: True if q == user else (False if full else kept(q))


def is_full(held: Nat, size: Nat) -> Bool:
    return KEPT_BYTES_MOST < held + size


def bytes_with(held: Nat, size: Nat) -> Nat:
    return (0 if is_full(held, size) else held) + size


def following(mappings: list[Nat]) -> list[Nat]:
    match mappings:
        case []:
            return []
        case [_, *rest]:
            return rest


def lists_without(lists: Fn[Nat, list[Nat]], here: Nat) -> Fn[Nat, list[Nat]]:
    return lambda i: following(lists(i)) if i == here else lists(i)


def state_without(kept: Fn[Nat, Bool], user: Nat) -> Fn[Nat, Bool]:
    return lambda q: False if q == user else kept(q)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
