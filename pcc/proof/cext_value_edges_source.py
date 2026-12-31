"""Actual context-selected C-extension callback mode.

The same synchronous tp_traverse receives a 32-byte private context,
containing a callback, context, direct-seen word and the object. The slot sentinel
retains the original first two words and ignores direct values. In slot mode only an actual
address is dispatched, with role 2 for the object's own type and with
role 1 otherwise; direct value visits are omitted.
In edge mode the address-bearing path reads the actual value and the
direct path takes that value itself. Both dispatch the separately
typed value callback. Neither fabricates a slot or invokes the
writable callback on a temporary. The application of this edge API
in the collector and callback-safe tp_clear transaction are not
established by this adapter cut.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Nat

class Observation(Data):
    pass

@dataclass(frozen=True)
class NoneSeen(Observation):
    pass

@dataclass(frozen=True)
class SlotSeen(Observation):
    address: Nat
    role: Nat

@dataclass(frozen=True)
class EdgeSeen(Observation):
    child: Nat

def slot_visit(edge_mode: Bool,address: Nat,child: Nat,
        valid: Bool,own_type: Bool) -> Observation:
    if not valid:
        return NoneSeen()
    if edge_mode:
        return EdgeSeen(child) if child!=0 else NoneSeen()
    return SlotSeen(address,2 if own_type else 1)

def direct_visit(edge_mode: Bool,child: Nat,valid: Bool) -> Observation:
    return EdgeSeen(child) if edge_mode and valid and child!=0 else NoneSeen()

def visit_status(edge_mode: Bool,direct_seen: Bool) -> Nat:
    return 2 if edge_mode and direct_seen else 1
