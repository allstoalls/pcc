"""Bind the actual stopped-world large-index slice to its loop projection."""
import ast
import hashlib
from pathlib import Path
import sys

from pcc.proof.extract_object_census import INDEX
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

NAME = "pcc_gc_managed_pointer_index_enumerate_slice"
DIGEST = "445b69bc8165fa58998cefb8c3daa93648a5107ecda0557bd3842f635ab6bfc7"


def translate(index=INDEX):
    tree = ast.parse(Path(index).read_text())
    validate_bindings(tree, {
        **{n: ("pcc.unsafe", n) for n in (
            "global_load_ptr", "global_addr", "ptr_is_null", "ptr_diff", "null",
            "store_i64", "load_i64", "load_ptr", "load_i32", "store_ptr",
            "define_global_ptr_null", "define_global_i64")},
        "i64": ("pcc", "i64"), "c_abi_export": ("pcc.extern", "c_abi_export"),
        NAME: ("function", NAME),
    })
    if hashlib.sha256(normalized(function(tree, NAME)).encode()).hexdigest() != DIGEST:
        raise ValueError("unsupported managed census slice")
    for declaration in ('define_global_ptr_null("pcc_py_gc_managed_pointer_slots")',
                        'define_global_i64("pcc_py_gc_managed_pointer_cap", 0)'):
        node = ast.parse(declaration).body[0]
        symbol = node.value.args[0].value
        owners = [n for n in tree.body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                  and n.value.args and isinstance(n.value.args[0], ast.Constant)
                  and n.value.args[0].value == symbol]
        if len(owners) != 1 or normalized(owners[0]) != normalized(node):
            raise ValueError("unsupported managed census global: " + symbol)
    return '''"""Stopped-world managed index slice, pinned actual AST ''' + DIGEST + '''.

The suffix is the physical slot stream starting at the actual cursor.
Stable live storage, nonnegative valid index/count/budget, exact flag-mask
predicate and disjoint output are premises. No claim across a back-shift
or an unlocked mutation. Capacity and budget decrease exactly as the
source increments total and examined. A null slot never reads flags.
For a non-null rebound table and active cursor, a changed table identity
resets the start to zero; already emitted old-table rows are not part of
the new ordered stream. Same-address back-shift/ABA and completed cursor
reactivation are not covered.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def start_position(previous: Nat, current: Nat, slot: Nat) -> Nat:
    return slot if previous == current else 0


def eligible(nonnull: Bool, required: Bool, excluded: Bool) -> Bool:
    if nonnull:
        return required and not excluded
    return False


def examined(rows: list[Nat], matches: Fn[Nat,Bool], capacity: Nat, budget: Nat) -> Nat:
    match capacity,budget,rows:
        case (0,_,_):
            return 0
        case (_,0,_):
            return 0
        case (_,_,[]):
            return 0
        case (_,_,[obj,*rest]):
            if matches(obj):
                return examined(rest,matches,capacity-1,budget-1)+1
            return examined(rest,matches,capacity,budget-1)+1


def writes(rows: list[Nat], matches: Fn[Nat,Bool], capacity: Nat, budget: Nat) -> list[Nat]:
    match capacity,budget,rows:
        case (0,_,_):
            return []
        case (_,0,_):
            return []
        case (_,_,[]):
            return []
        case (_,_,[obj,*rest]):
            if matches(obj):
                return [obj,*writes(rest,matches,capacity-1,budget-1)]
            return writes(rest,matches,capacity,budget-1)


def next_slot(start: Nat,rows: list[Nat],matches: Fn[Nat,Bool],capacity: Nat,budget: Nat) -> Nat:
    return start+examined(rows,matches,capacity,budget)


def done(rows: list[Nat], matches: Fn[Nat,Bool],capacity: Nat,budget: Nat) -> Bool:
    return examined(rows,matches,capacity,budget)==len(rows)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
