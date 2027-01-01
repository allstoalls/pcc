"""Project the stopped source subset's exact revalidation and deduplication."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

SOURCE = Path(extract.RUNTIME) / "freestanding_gc_cycle_collector.py"
HASHES = {
    "_prepare_subset": "42738190849e394802c56808016486ba6ad147659f040ca1bb8a314f2a5ffb90",
    "pcc_gc_cycle_collect_candidates": "df8347fdf14cab47533a0167462c9d6e1d7608e3a74ed7593fd6f22537a4a5ee",
    "_subset_node": "8c5235210902bf35f5de22cb27e41bcb8b5697674828e677e177b7d2f35b3fce",
    "_finish_subset": "58b974b427d5df9ace2d983ede7138ec0cc1d76a0d4bd6b0dd1041f0d0b20bf9",
}


def translate(source=SOURCE):
    tree = ast.parse(Path(source).read_text())
    expected = {name: ("pcc.unsafe", name) for name in (
        "malloc", "free", "load_ptr", "load_i32", "store_ptr", "store_i32",
        "store_i64", "ptr_add", "ptr_eq", "ptr_is_null", "null",
        "global_addr", "global_store_ptr", "global_load_ptr",
    )}
    expected.update({name: ("function", name) for name in HASHES})
    expected["c_abi_export"] = ("pcc.extern", "c_abi_export")
    expected["extern"] = ("pcc.extern", "extern")
    expected["_collect"] = ("function", "_collect")
    validate_bindings(tree, expected)
    for name, digest in HASHES.items():
        if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != digest:
            raise ValueError("unsupported subset preparation source: " + name)
    preparation = [n for n in ast.walk(function(tree, "_collect")) if isinstance(n, ast.Call)
                   and isinstance(n.func, ast.Name) and n.func.id == "_prepare_subset"]
    if len(preparation) != 1 or ast.unparse(preparation[0]) != "_prepare_subset(pairs, candidate_count)":
        raise ValueError("changed subset capacity passage")
    constants = {"_SUBSET_NODE": 0, "_SUBSET_OBJECT": 8, "_SUBSET_RECORD_BYTES": 16, "_SUBSET_CANDIDATE": 4}
    for name, value in constants.items():
        bindings = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store)]
        assignments = [n for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1
                       and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
        if len(bindings) != 1 or len(assignments) != 1 or not isinstance(assignments[0].value, ast.Constant) or assignments[0].value.value != value:
            raise ValueError("changed subset constant: " + name)
    index_binding = [n for n in tree.body if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "py_gc_index_find" for t in n.targets)]
    index_stores = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "py_gc_index_find" and isinstance(n.ctx, ast.Store)]
    if len(index_binding) != 1 or len(index_stores) != 1 or ast.unparse(index_binding[0]) != "py_gc_index_find = extern('py_gc_index_find', (c_ptr,), c_ptr)":
        raise ValueError("changed subset current-index binding")
    return '''"""Successful source _prepare_subset projection in a stable stopped view.

The actual loop validates both the current index and the node's object
identity, excludes the full-view/candidate bits and appends one record
while setting the candidate bit. Records are address hints, not
counted holds. Allocation failure returns -1 before publishing; this
projection describes the successful array and candidate-bit changes.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data
from pcc.proof.prelude import List,Cons,Nil,Maybe,Just,Nothing

class Candidate(Data):pass

@dataclass(frozen=True)
class Hint(Candidate):
    obj:Nat
    node:Nat

class Prepared(Data):pass

@dataclass(frozen=True)
class Selected(Prepared):
    rows:List[Candidate]
    marked:Fn[Nat,Bool]

def names(value:Maybe[Nat],wanted:Nat)->Bool:
    match value:
        case Nothing():return False
        case Just(found):return found==wanted

def eligible(p:Candidate,index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool])->Bool:
    return names(index(p.obj),p.node) and (names(owner(p.node),p.obj) and not (marked(p.node) or full(p.node)))

def tagged(marked:Fn[Nat,Bool],node:Nat)->Fn[Nat,Bool]:
    return lambda q:node==q or marked(q)

def select(hints:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool])->Prepared:
    match hints:
        case Nil():return Selected(Nil(),marked)
        case Cons(p,rest):
            if eligible(p,index,owner,full,marked):
                tail=select(rest,index,owner,full,tagged(marked,p.node))
                return Selected(Cons(p,tail.rows),tail.marked)
            return select(rest,index,owner,full,marked)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
