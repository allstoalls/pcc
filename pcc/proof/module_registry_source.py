"""Stable namespace registry publication and retained result projection.

A valid exact dict receives an exact string key and valid owned candidate;
the serialized lookup/insert transaction preserves an existing value.
The private registry is never exposed for mutation or replacement. The
cache mutex guards the empty slot, whose registered physical root gains
the candidate's reference before any successful read. The name-key
directory's published entry remains live. These are scoped premises, not
an arbitrary dictionary or platform memory-ordering proof.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat

def choose(bound:Bool,old:Nat,candidate:Nat)->Nat:
    return old if bound else candidate

def cache_next(bound:Bool,registered:Bool,old:Nat,candidate:Nat)->Nat:
    if bound:
        return old
    if registered:
        return candidate
    return 0

def transfer_cache(bound:Bool,registered:Bool)->Bool:
    if bound:
        return False
    return registered

def local_after_publish(transferred:Bool)->Nat:
    return 0 if transferred else 1

def published_owner(transferred:Bool)->Nat:
    return 1 if transferred else 0

def losing_drop(transferred:Bool)->Nat:
    return local_after_publish(transferred)

def retained_result(outside:Nat)->Nat:
    return outside+2

def borrowed_result(outside:Nat)->Nat:
    return outside+1

def rooted_retry_matches(observed_used:Nat,current_used:Nat)->Bool:
    return observed_used==current_used

def insert_allowed(bound:Bool,tables:Bool,same_used:Bool,free:Bool)->Bool:
    if bound:
        return False
    return tables and same_used and free
