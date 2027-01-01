"""Completed private-slot admission and cursor projection.

A successful retained concurrent scan still is not ownership of the
mutable slot. The classified families return the existing stopped sentinel.
The LIST flag is type-specific and set by the private frame constructor;
unmarked lists use the ordinary synchronized list entry. Virtual thread
and channel pointer readers use stopped turns, not the scheduler mutex.
Exception, iterator and file mutable owner slots use stopped turns too.
Tuple construction can become tracked before its remaining plain stores;
function members and class metadata are mutable after tracking.
Descriptors publish initial owner slots before tracking. Derived property
doc lookup may expose the tracked descriptor via gc.get_objects(); the late
write, reinitialization, public mutations and concurrent visits all use
the same container stripe in container mode.
Object/flag
identity, a successful stop and the existing exact disposition proof are
premises. The Done value below is only the absence of a request in this
projection, not a completed physical visit. No statement about other
object families is made here. A raw writable instance dictionary alias has a
separate post-stripe admission in gc_instance_dict_alias_source.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat
from pcc.proof.gc_cext_stop_resume_source import NeedStop, Done, ScanResult

def payload_edges(outside:Nat,waiting:Bool,ring:Bool)->Nat:
    # Only the two distinct owning slots are projected. The queue arm
    # points to a raw group whose root owns the task, not its payload.
    return outside+(1 if waiting else 0)+(1 if ring else 0)

def publish_ring(outside:Nat,accepted:Bool)->Nat:
    return payload_edges(outside,True,accepted)

def retire_waiter(outside:Nat,accepted:Bool)->Nat:
    return payload_edges(outside,False,accepted)

def private_list(tag: Nat, flag: Bool) -> Bool:
    return tag == 5 and flag

def requires_stop(tag: Nat, flag: Bool, cext: Bool) -> Bool:
    return cext or tag == 15 or tag == 20 or tag == 28 or tag == 29 or tag == 30 or tag == 31 or tag == 12 or tag == 14 or tag == 27 or tag == 13 or tag == 9 or tag == 10 or tag == 7 or private_list(tag, flag)

# The actual scan enters this stripe for all three exact descriptor tags.
def descriptor_stripe(tag:Nat)->Bool:
    return tag == 101 or tag == 102 or tag == 103

# The ordinary initial private stores precede tracking. After that cut,
# constructor-derived doc and public replacement both use the field transaction.
def write_needs_field_transaction(tracked:Bool)->Bool:
    return tracked

def stopped_request(tag:Nat,flag:Bool,cext:Bool,concurrent:Bool,live:Bool)->Bool:
    return concurrent and live and requires_stop(tag,flag,cext)

def request_projection(tag:Nat,flag:Bool,cext:Bool,concurrent:Bool,live:Bool)->ScanResult:
    return NeedStop() if stopped_request(tag,flag,cext,concurrent,live) else Done()
