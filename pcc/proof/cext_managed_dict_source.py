"""Fixed-size extension managed dictionary at its actual owning word.

The projection covers the successful fixed-size type-ready path, the
offset/extent guard, visitor and clearing address, and suppression of
the duplicate subtype visit. The aligned-offset arithmetic is expressed
by its quotient/remainder representation; the owning object, valid
type layout, stable slot and extension callback protocol remain actual
witnesses. Arbitrary extension traversals and concurrent unsynchronized
extension mutation are not admitted.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,nonneg
from pcc.proof.memory import Ptr,At,Null,Memory,Link,put

def rounded(q:Nat,r:Nat)->Nat:
    return 8*q if r==0 else 8*(q+1)

def dict_slot(owner:Nat,offset:Nat,extent:Nat,valid:Bool)->Ptr:
    return At(owner,offset) if valid and (0<offset and offset+8<=extent) else Null()

def managed_slot(owner:Nat,offset:Nat,extent:Nat,valid:Bool,managed:Bool)->Ptr:
    return dict_slot(owner,offset,extent,valid) if managed else Null()

def subtype_slot(owner:Nat,offset:Nat,managed:Bool)->Ptr:
    return Null() if managed else (At(owner,offset) if 0<offset else Null())

def should_visit(nonnull:Bool,present:Bool)->Bool:
    return nonnull and present

def cleared_word(m:Memory,owner:Nat,offset:Nat)->Memory:
    return put(m,At(owner,offset),0,Link(Null()))
