"""Actual finite table-depth unlock/reacquire loop projections.

The acquired table depth is read once under owner identity; the source loops
released < depth and acquired < depth each count one successful physical or
nested operation, returning/consuming exactly the saved depth. All table
locks present on entry are removed before the world is resumed and restored
only after reacquiring the world. A released depth of zero is not a lock.
An already owned table on reacquisition aborts rather than silently double
counting a callback's unbalanced ownership. The actual world functions have
the same finite successful depth loops; resume decrements a nested depth
and clears the last stop, stop creates the first and nests subsequent
successful stops. The thread record's released-depth word adds the saved
depth before release and subtracts precisely that token on restoration.
World admission, CAS exclusivity and eventual success are separate premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import monus
from pcc.proof.lock_handoff_source import table_acquire_depth, table_release_depth


def unlock_steps(remaining: Nat,depth: Nat) -> Nat:
    match remaining:
        case 0:
            return depth
        case _:
            return unlock_steps(remaining-1,table_release_depth(depth))


def lock_steps(remaining: Nat,depth: Nat) -> Nat:
    match remaining:
        case 0:
            return depth
        case _:
            return lock_steps(remaining-1,table_acquire_depth(depth))


def world_release_steps(remaining: Nat,depth: Nat) -> Nat:
    match remaining:
        case 0:
            return depth
        case _:
            return world_release_steps(remaining-1,monus(depth,1))


def world_stop_steps(remaining: Nat,depth: Nat) -> Nat:
    match remaining:
        case 0:
            return depth
        case _:
            return world_stop_steps(remaining-1,depth+1)


def note_world_released(old: Nat,token: Nat) -> Nat:
    return old+token


def note_world_restored(old: Nat,token: Nat) -> Nat:
    return monus(old,token)
