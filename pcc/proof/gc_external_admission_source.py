"""Caller-owned initialization failure and static publication cut.

The external caller already owns valid storage before the header writes.
The cut begins after those writes: a negative exact registration result
returns NULL without release or an added key. Successful initialization
has further type/size writes not modeled by the failure cut. Process-
lifetime static image records, ASCII ready bits and static C header
publication occur only after nonnegative registration. Image lifetime,
valid caller storage and dynamic-loader leases are separate premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Int,Bool,nonneg
from pcc.proof.memory import Memory,Ptr,Out,Done,Fault,Null

def external_reject(m:Memory,registration:Int)->Out[Ptr]:
    return Done(m,Null()) if registration<nonneg(0) else Fault()

def static_publish_allowed(registration:Int)->Bool:
    return not registration<nonneg(0)
