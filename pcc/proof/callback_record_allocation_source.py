"""Nonnegative count entry of the actual callback-record capture.

The runtime returns null for count zero and aborts for a nonempty
allocation failure or the explicit count/byte-size overflow guard.
A successful raw allocation returns a base pointer and enters the
source-bound capture loop.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.memory import Memory,World,Ptr,Out,Done,Fault,At,Null,bind,malloc
from pcc.proof.callback_record_capture_source import capture_loop

def capture_allocated(m:Memory,array:Ptr,p:Ptr,count:Nat,fuel:Nat)->Out[Ptr]:
    match p:
        case At(b,0):
            return bind(capture_loop(fuel,m,array,b,count,0),lambda m:lambda _:Done(m,At(b,0)))
        case _:
            return Fault()

def capture_records(w:World,m:Memory,array:Ptr,count:Nat,fuel:Nat)->Out[Ptr]:
    if count==0:return Done(m,Null())
    if 576460752303423487<count:return Fault()
    return bind(malloc(w,m,nonneg(count*16)),lambda m:lambda p:capture_allocated(m,array,p,count,fuel))
