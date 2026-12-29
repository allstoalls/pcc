"""Source-bind the production callback hold identity repair."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

SOURCE = Path(extract.RUNTIME) / "freestanding_gc_backend0_collector.py"
HASHES = {
    "_capture_callback_holds": "a4835a2e3bf9f2e8d7c27fd0005379835fe960d1a09796d2f8e87899ba0372ee",
    "_maybe_finalize_unreachable": "ba575563acd486131170658d7f65579d97bf4190762124628eedb46c6a520b81",
    "_revalidate_callback_holds": "40a3339623dee6947efe14767441d20aa21d5dec2354390b9f4c05003dbfb43b",
    "_append_dropped_holds": "0a5557aa340ac019b3a1d107299ab0a2c814959e0464296a0ebd41073d530585",
    "_collect": "10698c58a4082f933d07d71f39154109a655399fd056917546994687ad52aae4",
    "_settle_value_only_clear": "43424bc763fe1d7042d5276709bf9e413fbc86ddd798c887c2420581b0205279",
}
CONSTANTS = {"_CALLBACK_RECORD_BYTES": 16, "_CALLBACK_OBJECT": 0, "_CALLBACK_STATE": 8,
             "_CALLBACK_ZERO": 1, "_CALLBACK_DROPPED": 2, "_COLLECTOR_HELD": 32}


def translate(source=SOURCE):
    tree = ast.parse(Path(source).read_text())
    validate_bindings(tree, {
        **{n: ("function", n) for n in HASHES},
        **{n: ("other", n) for n in CONSTANTS},
        **{n: ("pcc.unsafe", n) for n in ("malloc", "free", "load_ptr", "store_ptr", "load_i64",
                                         "store_i64", "load_i32", "store_i32", "ptr_add",
                                         "ptr_is_null", "ptr_eq", "null")},
        "py_gc_index_find": ("other", "py_gc_index_find"),
        "py_incref": ("other", "py_incref"),
        "py_decref": ("other", "py_decref"),
        **{n: ("pcc.extern", n) for n in ("extern", "c_abi_export", "c_ptr", "c_void")},
    })
    for name, digest in HASHES.items():
        if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != digest:
            raise ValueError("unsupported callback hold source: " + name)
    for name, val in CONSTANTS.items():
        expected = ast.parse(f"{name} = {val}").body[0]
        matches = [n for n in tree.body if isinstance(n, ast.Assign) and
                   any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
        if len(matches) != 1 or normalized(matches[0]) != normalized(expected):
            raise ValueError("unsupported callback hold layout: " + name)
    for name, sig in (("py_gc_index_find", "(c_ptr,), c_ptr"), ("py_incref", "(c_ptr,), c_void"),
                      ("py_decref", "(c_ptr,), c_void")):
        expected = ast.parse(f'{name} = extern("{name}", {sig})').body[0]
        matches = [n for n in tree.body if isinstance(n, ast.Assign) and
                   any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
        if len(matches) != 1 or normalized(matches[0]) != normalized(expected):
            raise ValueError("unsupported callback hold ABI: " + name)
    return '''"""Successful callback-hold capture, identity revalidation and release.

A captured record names the held object and its original node identity.
Callbacks consume the captured object, not saved node storage. After
world/table reacquisition, a current lookup must be nonnull and agree
with saved node, actual owner and hold bit. Only a validated entry may
be consumed by object disposal; a dropped entry is nulled in the candidate
array, then its original captured object is appended once to survivors.
The release array is normal survivors followed by dropped holds.

Stable acquired object ownership, exact current index reads, private raw
record/array storage, actual disposal decision and nonwrapping sizes are
explicit runtime premises. This cut proves identity/accounting, not all
concurrent allocator, callback or deallocator effects.
"""
from __future__ import annotations

from dataclasses import dataclass
from pcc.proof.prelude import List, Cons, Nil, Maybe, Nothing, Just
from pcc.proof.runtime import Data, Nat, Bool


class Record(Data):
    pass


@dataclass(frozen=True)
class EmptyRecord(Record):
    pass


@dataclass(frozen=True)
class Captured(Record):
    obj: Nat
    saved: Nat
    current: Nat
    owner: Nat
    held: Bool
    retire: Bool


class Outcome(Data):
    pass


@dataclass(frozen=True)
class NoHold(Outcome):
    pass


@dataclass(frozen=True)
class Consumed(Outcome):
    obj: Nat


@dataclass(frozen=True)
class Survivor(Outcome):
    obj: Nat


@dataclass(frozen=True)
class Dropped(Outcome):
    obj: Nat


def valid(r: Record) -> Bool:
    match r:
        case EmptyRecord():
            return False
        case Captured(obj,saved,current,owner,held,_):
            return not (current==0) and (current==saved and (owner==obj and held))


def callback_object(r: Record) -> Maybe[Nat]:
    match r:
        case EmptyRecord():
            return Nothing()
        case Captured(obj,_,_,_,_,_):
            return Just(obj)


def candidate(r: Record) -> Maybe[Nat]:
    match r:
        case EmptyRecord():
            return Nothing()
        case Captured(_,_,current,_,_,_):
            return Just(current) if valid(r) else Nothing()


def classify(r: Record) -> Outcome:
    match r:
        case EmptyRecord():
            return NoHold()
        case Captured(obj,_,_,_,_,retire):
            return (Consumed(obj) if retire else Survivor(obj)) if valid(r) else Dropped(obj)


def outcomes(records: List[Record]) -> List[Outcome]:
    match records:
        case Nil():
            return Nil()
        case Cons(r,rest):
            return Cons(classify(r),outcomes(rest))
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
