"""Source-bound incremental scan protocol, not a proof of all writers.

Route 0: no visit; 1: request the stopped turn; 2: graph-locked visit;
3: graph and object stripe; 4: stopped visit. A live hold is 1 (counted)
or 2 (immortal). Callers have acquired the real graph/world lease and
excluded a materialized exact collection; the stipulated held value is
the result of the actual shard-locked admission. Unknown/malformed
objects are not proved valid by the route; this is a control projection. The route below is the pre-alias
admission; a raw writable instance dict has an additional post-stripe
admission in gc_instance_dict_alias_source.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat
from pcc.proof.prelude import List, Cons, Nil, monus
from pcc.proof.gc_private_scan_source import requires_stop

def stripe(tag: Nat) -> Bool:
    return tag == 5 or tag == 6 or tag == 8 or tag == 200 or tag == 11 or tag == 101 or tag == 19 or tag == 102 or tag == 103 or tag == 35 or tag >= 104

def route(tag: Nat, frame: Bool, cext: Bool, concurrent: Bool,
          present: Bool, held: Nat) -> Nat:
    if not present:
        return 0
    if not concurrent:
        return 4
    if held == 0:
        return 0
    if requires_stop(tag,frame,cext):
        return 1
    return 3 if stripe(tag) else 2

def visits(r: Nat) -> Bool:
    return r == 2 or r == 3 or r == 4

def takes_stripe(r: Nat) -> Bool:
    return r == 3

def releases(r: Nat, held: Nat) -> Nat:
    # The stopped and null paths never acquire a concurrent reference.
    return 1 if (r == 1 or r == 2 or r == 3) and held == 1 else 0

def opaque_fallback(r: Nat, handled: Bool) -> Bool:
    return r == 4 and not handled

def stripe_enter(word: Nat) -> Nat:
    return word + 9007199254740992 + 1

def stripe_exit(word: Nat) -> Nat:
    return monus(monus(word,9007199254740992),1)

def routes(tags: List[Nat], frame: Bool, cext: Bool, expected: Nat) -> Bool:
    match tags:
        case Nil():
            return True
        case Cons(tag, rest):
            return route(tag,frame,cext,True,True,1) == expected and routes(rest,frame,cext,expected)
