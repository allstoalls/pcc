"""Completed private-slot admission and cursor projection.

A successful retained concurrent scan still is not ownership of the
mutable slot. The classified families return the existing stopped sentinel.
The LIST flag is type-specific and set by the private frame constructor;
unmarked lists use the ordinary synchronized list entry. Object/flag
identity, a successful stop and the existing exact disposition proof are
premises. The Done value below is only the absence of a request in this
projection, not a completed physical visit. No statement about other
object families is made here.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat
from pcc.proof.gc_cext_stop_resume_source import NeedStop, Done, ScanResult

def private_list(tag: Nat, flag: Bool) -> Bool:
    return tag == 5 and flag

def requires_stop(tag: Nat, flag: Bool, cext: Bool) -> Bool:
    return cext or tag == 15 or tag == 20 or tag == 28 or tag == 29 or private_list(tag, flag)

def stopped_request(tag:Nat,flag:Bool,cext:Bool,concurrent:Bool,live:Bool)->Bool:
    return concurrent and live and requires_stop(tag,flag,cext)

def request_projection(tag:Nat,flag:Bool,cext:Bool,concurrent:Bool,live:Bool)->ScanResult:
    return NeedStop() if stopped_request(tag,flag,cext,concurrent,live) else Done()
