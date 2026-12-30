"""Internal raw buffer ownership and bounded dependency search."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.prelude import monus

# The marker is set only after pointer membership and returned-owner
# equality, and after publishing the actual managed graph edge.
def adopted(member:Bool,owner_matches:Bool,edge:Bool)->Bool:
    return member and owner_matches and edge

def external_root(active:Bool,internal:Bool)->Bool:
    return active and not internal

def protected(active:Bool,internal:Bool,edge:Bool)->Bool:
    return not active or external_root(active,internal) or edge

def reachable_through_owner(manager_root:Bool,edge:Bool)->Bool:
    return manager_root and edge

# Successful release starts a fresh search. A blocked row instead advances
# one index without consuming a callback. The final fallback retains any
# unresolved pending resource.
def ordered_dependency(inner:Nat,resource:Nat,outer:Nat)->Bool:
    return inner<resource and resource<outer

def budget(count:Nat,attempts:Nat,index:Nat)->Nat:
    return monus(count,attempts)*(count+1)+monus(count,index)
