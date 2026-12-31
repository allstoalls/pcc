"""Supported extension writable-slot adapter and deliberate omission.

Py_VISIT uses pcc_capi_visit_slot with the actual field address.
When its visit pointer equals the extension sentinel and both
context and callback are present, it invokes the original slot
visitor on that address with role 1. The address of the object's own
type goes out with role 2 instead, as the class of an ordinary
instance does: it is an edge, and the clearing visitor leaves it to
tp_dealloc. The i64 adapter reuses that
role/address with the original context. A value-only direct
sentinel invocation returns zero without dispatching a slot.
The generic clearing visitor writes through role-1 addresses,
so a temporary local slot cannot stand in for a real field.

The projection presupposes synchronous, valid extension code and
distinct owning fields, with their actual counted references.
It does not establish arbitrary tp_traverse completeness or
termination. The slot-only direct-value omission is intentional: read-only value
adapters and scoped clear callbacks have separate contracts. This
is not full C-extension GC qualification.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat

def slot_dispatched(slot: Bool,visitor: Bool,sentinel: Bool,context: Bool,callback: Bool) -> Bool:
    return slot and visitor and sentinel and context and callback

def direct_value_dispatched() -> Bool:
    return False

def dispatched_role(own_type: Bool) -> Nat:
    return 2 if own_type else 1

def cleared(role: Nat) -> Bool:
    return role==1
