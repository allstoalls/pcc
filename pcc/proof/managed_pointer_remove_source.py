"""Actual managed-pointer removal projection.
Actual remove AST: cac76227bb095ba09f1010e5e2cc7e07a2798bd9d24dbd50ec09bb7f19e6ae34

Under exclusive stable table ownership the initial hit identifies the
logical hole. Physical removal copies a live probe key into that hole,
then moves the logical hole to the probe (which is still physically
occupied until overwritten/cleared). The unchosen branch writes nothing.
At the first physical zero the loop clears the final logical hole and
decrements the count once. The cyclic mask is interpreted at admitted
power-of-two capacity with bounded physical addresses. This projection
does not yet prove scan termination, lookup reachability after removal,
or concurrent read safety. For a finite list of selected moves with
distinct in-bounds hole/probe and nonzero moved keys, the proof establishes
identity multiplicity and occupied count after clearing the final hole.
The actual scan must still be proved to produce such a finite trace.
"""
from __future__ import annotations
from pcc.proof.runtime import Fn, Nat, Bool
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_probe_roster_source import distance
from pcc.proof.prelude import monus


def move_selected(cap: Nat,home: Nat,hole: Nat,probe: Nat,key: Nat) -> Bool:
    return not (key==0) and distance(cap,home,probe)>=distance(cap,hole,probe)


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
