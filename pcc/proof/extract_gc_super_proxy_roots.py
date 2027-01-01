"""Bind the super proxy's stored-operand prefix and result root protocol."""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
from pcc.proof.extract import RUNTIME
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(RUNTIME)
PINS = {
    ("py_class_members.py", "_super_proxy_getattr"): "7014c0fdc45839809ff6627ed367b316fb95e126c9ca24f28ca939f012174353",
    ("py_class.py", "py_instance_load_stored_field"): "e10c9e3e392d0da61124f0076c9c482a95ee2518faf46726b8a3fbc14ddc7411",
    ("py_class.py", "_instance_field_load"): "498108c520475de6f00e1d405d362451348cc801d34a67b5abf2f1872f795034",
    ("freestanding_gc_root_operations.py", "pcc_gc_take_slot"): "3fe3b0b0e8ed4bc8a3447f4746826b56cdaed67f511ee8124756b1ef3809ca29",
    ("py_obj.py", "pcc_gc_frame_enter"): "2dfe8f4f4caf1a34044d20609373eee7c454c71fe4137d8fbf6f1c342eca377d",
    ("py_obj.py", "pcc_gc_frame_leave"): "d6921bda7521951e7b21d37afc648f2954687fca67ee3db0e415c5ad77d7a629",
}

MODEL = '''"""Source-bound super operand root prefix and result transfer.

The caller's receiver is a borrowed frame. Each successful non-null
stored-field read gives an owner to the next slot. Error or unbound
stops before incrementing the index. Reverse prefix cleanup never
clears the result slot, and take_slot transfers the result without
a count change after both frames have left.
"""
from __future__ import annotations

from dataclasses import dataclass
from pcc.proof.runtime import Data, Nat, Bool
from pcc.proof.prelude import List, Nil, Cons, Maybe, Nothing, Just
from pcc.proof.callback_hold_ownership import append
from pcc.proof.collector_finish import size_of


class Read(Data):pass


@dataclass(frozen=True)
class Owned(Read):
    value:Nat


@dataclass(frozen=True)
class Unbound(Read):pass


@dataclass(frozen=True)
class Rejected(Read):pass


def operand_limit()->Nat:
    return 3


def result_slot()->Nat:
    return 3


def owned_frame_words()->Nat:
    return 4


def borrowed_frame_words()->Nat:
    return 1


def prefix(reads:List[Read],limit:Nat)->List[Nat]:
    match limit,reads:
        case 0,_:return Nil()
        case _,Nil():return Nil()
        case _,Cons(Owned(v),rest):return Cons(v,prefix(rest,limit-1))
        case _,Cons(_,rest):return Nil()


def cleanup_indices(index:Nat)->List[Nat]:
    match index:
        case 0:return Nil()
        case _:return Cons(index-1,cleanup_indices(index-1))


def cleanup_values(vals:List[Nat])->List[Nat]:
    match vals:
        case Nil():return Nil()
        case Cons(v,rest):return append(cleanup_values(rest),Cons(v,Nil()))


def result_ready(reads:List[Read],error:Bool)->Bool:
    return size_of(prefix(reads,operand_limit()))==operand_limit() and not error


def transfer_result(result:Maybe[Nat])->Maybe[Nat]:
    return result
'''


def translate(root: Path = ROOT) -> str:
    root = Path(root)
    trees = {}
    for (file, name), digest in PINS.items():
        tree = trees.setdefault(file, ast.parse((root / file).read_text()))
        validate_bindings(tree, {name: ("function", name)})
        if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != digest:
            raise ValueError("changed super operand root protocol: " + name)
    tree = trees["py_class_members.py"]
    constants = {}
    globals_ = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            if isinstance(n.value, ast.Constant):
                constants[n.targets[0].id] = n.value.value
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name):
            if n.value.func.id == "define_global_i32" and len(n.value.args) >= 2:
                a, b = n.value.args[:2]
                if isinstance(a, ast.Constant) and a.value in {"pcc_super_proxy_borrowed", "pcc_super_proxy_owned"}:
                    globals_[a.value] = ast.literal_eval(b)
    if any(constants.get(name) != value for name, value in (
        ("_SUPER_THIS_CLASS", 0), ("_SUPER_SELF", 1), ("_SUPER_SELF_CLASS", 2),
        ("_SUPER_OPERAND_COUNT", 3), ("_SUPER_RESULT", 3),
    )) or globals_ != {"pcc_super_proxy_borrowed": -1, "pcc_super_proxy_owned": 4}:
        raise ValueError("changed super operand/root frame geometry")
    return MODEL


if __name__ == "__main__":
    print(translate(), end="")
