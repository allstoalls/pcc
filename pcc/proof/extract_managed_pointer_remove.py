"""Bind the actual managed-pointer backshift's logical-hole transitions."""
import ast
import hashlib
from pathlib import Path
import sys
from pcc.proof.extract_primary_side_index import INDEX, function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof import extract_managed_pointer_insert as insert

DIGEST = "cac76227bb095ba09f1010e5e2cc7e07a2798bd9d24dbd50ec09bb7f19e6ae34"


def translate(index=INDEX):
    tree=ast.parse(Path(index).read_text())
    name="pcc_gc_managed_pointer_index_remove"
    validate_bindings(tree,{
        **{n:("pcc.unsafe",n) for n in ("ptr_is_null","is_tagged_int","global_load_ptr","global_addr",
                                        "load_i64","load_ptr","store_ptr","store_i64","null")},
        **{n:("function",n) for n in (name,"_managed_pointer_find_slot","pcc_gc_index_py_hash_ptr")},
        "i64":("pcc","i64"),"c_abi_export":("pcc.extern","c_abi_export"),
    })
    if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=DIGEST:
        raise ValueError("unsupported managed pointer removal")
    if insert.translate(index)!=(Path(__file__).parent/"managed_pointer_insert_source.py").read_text():
        raise ValueError("unsupported managed pointer table projection")
    return '''"""Actual managed-pointer removal projection.
Actual remove AST: '''+DIGEST+'''

Under exclusive stable table ownership the initial hit identifies the
logical hole. Physical removal copies a live probe key into that hole,
then moves the logical hole to the probe (which is still physically
occupied until overwritten/cleared). The unchosen branch writes nothing.
At the first physical zero the loop clears the final logical hole and
decrements the count once. The cyclic mask is interpreted at admitted
power-of-two capacity with bounded physical addresses. This projection
does not yet prove lookup reachability after removal or concurrent
read safety. For a finite list of selected moves with
distinct in-bounds hole/probe and nonzero moved keys, the proof establishes
identity multiplicity and occupied count after clearing the final hole.
The bounded scan below reads the next cyclic slot from the evolving
physical table, moves the old hole only when the source condition holds,
and stops on the first physical zero. The bound is a proof device, not
a runtime fallback; exhaustion is inadmissible for a nonfull table.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Fn, Nat, Bool, Data
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_probe_roster_source import distance, power_two, physical_index
from pcc.proof.prelude import monus


def move_selected(cap: Nat,home: Nat,hole: Nat,probe: Nat,key: Nat) -> Bool:
    return not (key==0) and distance(cap,home,probe)>=distance(cap,hole,probe)


class Scan(Data):
    pass


@dataclass(frozen=True)
class ReachedEmpty(Scan):
    moves: list[Nat]


@dataclass(frozen=True)
class ScanExhausted(Scan):
    moves: list[Nat]


def scan_moves(result: Scan) -> list[Nat]:
    match result:
        case ReachedEmpty(moves):
            return moves
        case ScanExhausted(moves):
            return moves


def scan_completed(result: Scan) -> Bool:
    match result:
        case ReachedEmpty(_):
            return True
        case ScanExhausted(_):
            return False


def prepend_move(probe: Nat,result: Scan) -> Scan:
    match result:
        case ReachedEmpty(moves):
            return ReachedEmpty([probe,*moves])
        case ScanExhausted(moves):
            return ScanExhausted([probe,*moves])


def scan(bits: Nat,origin: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],hole_at: Nat) -> Scan:
    match n:
        case 0:
            return ScanExhausted([])
        case _:
            probe=physical_index(bits,origin,t)
            hole=physical_index(bits,origin,hole_at)
            key=read(probe)
            if key==0:
                return ReachedEmpty([])
            if move_selected(power_two(bits),home(key),hole,probe,key):
                return prepend_move(probe,scan(bits,origin,t+1,n-1,
                    lambda q:word(read,hole,key,q),home,t))
            return scan(bits,origin,t+1,n-1,read,home,hole_at)


def logical_word(read: Fn[Nat,Nat],hole: Nat,q: Nat) -> Nat:
    return word(read,hole,0,q)


def moved_word(read: Fn[Nat,Nat],hole: Nat,probe: Nat,q: Nat) -> Nat:
    return logical_word(lambda i:word(read,hole,read(probe),i),probe,q)


def final_words(read: Fn[Nat,Nat],hole: Nat,moves: list[Nat],q: Nat) -> Nat:
    match moves:
        case []:
            return logical_word(read,hole,q)
        case [probe,*rest]:
            return final_words(lambda i:word(read,hole,read(probe),i),probe,rest,q)


def valid_moves(hole: Nat,moves: list[Nat],n: Nat) -> Bool:
    match moves:
        case []:
            return True
        case [probe,*rest]:
            return (probe<n) and (not (probe==hole) and valid_moves(probe,rest,n))


def live_moves(read: Fn[Nat,Nat],hole: Nat,moves: list[Nat]) -> Bool:
    match moves:
        case []:
            return True
        case [probe,*rest]:
            return not (read(probe)==0) and live_moves(
                lambda i:word(read,hole,read(probe),i),probe,rest)


def token(value: Nat,target: Nat) -> Nat:
    if value==target:
        return 1
    return 0


def multiplicity(read: Fn[Nat,Nat],target: Nat,n: Nat) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            return multiplicity(read,target,n-1)+token(read(n-1),target)


def final_count(count: Nat) -> Nat:
    return monus(count,1)
'''


if __name__=="__main__":
    sys.stdout.write(translate())
