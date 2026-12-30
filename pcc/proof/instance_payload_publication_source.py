"""Completed payload-owner publication at a valid tracked instance slot.

The actual field store's sole-thread success branch is possible only
before another thread can run. A concurrent collector is admitted only
in threaded atomic container mode. A valid user-instance scan holds
the same object stripe; the writer's fast and store-plan branches both
use it. The state projection accounts for an ordinary successful retain
of the new edge, its publication under the lock, and the one displaced
owner's release (terminal/user-code finish after unlocking). Counts of
other owners, object/slot identity, and platform lock exclusion are
premises; arbitrary third-party references and invalid layouts are not
claimed here. The source-bound seven writer routines cover creation/copy
of builtin payloads; not every instance writer or reader.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat

def mode_after(frozen:Bool,probe:Bool,mode:Bool)->Bool:
    if frozen:
        return mode
    return mode if probe else True

def writer_route(alone:Bool, shortcut:Bool, containers:Bool, fast:Bool)->Nat:
    if alone and shortcut:
        return 1
    if containers:
        return 2
    return 3

def uses_stripe(r:Nat)->Bool:
    return r==2

def units(present:Bool)->Nat:
    return 1 if present else 0

def total(outside:Nat,slot:Bool,temporary:Bool)->Nat:
    return outside+units(slot)+units(temporary)

def prepared_new(outside:Nat,new:Bool)->Nat:
    return total(outside,False,new)

def published_new(outside:Nat,new:Bool)->Nat:
    return total(outside,new,False)

def before_old(outside:Nat,old:Bool)->Nat:
    return total(outside,old,False)

def displaced_old(outside:Nat,old:Bool)->Nat:
    return total(outside,False,old)

def finished_old(outside:Nat)->Nat:
    return total(outside,False,False)

def prepared_alias(outside:Nat)->Nat:
    return total(outside,True,True)

def finished_alias(outside:Nat)->Nat:
    return total(outside,True,False)
