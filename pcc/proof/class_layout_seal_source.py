"""Completed graph-serialized layout operations for ordinary classes.

A class has a valid constructed field count, one reserved slot and an
optional appended payload slot. Extent fits the signed metadata word.
Reserve and first seal are serialized by the same actual graph lock.
A subsequent acquire observation of the seal cannot precede its release.
The sealed fields and size are unchanged by any later legal reserve.
Construction, reclassification and scanner use the same geometry.
Arbitrary raw alias writes and nonordinary layout are outside this cut.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Nat
from pcc.proof.prelude import Cons, Nil, List
from pcc.proof.class_slot_roles_source import physical_instance_size, instance_fields_count

class Shape(Data):
    pass

@dataclass(frozen=True)
class S(Shape):
    fields: Nat
    payload: Bool
    sealed: Bool

def reserve(shape: Shape) -> Shape:
    match shape:
        case S(fields,payload,sealed):
            if payload or sealed:
                return shape
            return S(fields,True,False)

def accepted(shape: Shape) -> Bool:
    match shape:
        case S(fields,payload,sealed):
            return payload or not sealed

def seal(shape: Shape) -> Shape:
    match shape:
        case S(fields,payload,sealed):
            return S(fields,payload,True)

def size(shape: Shape) -> Nat:
    match shape:
        case S(fields,payload,sealed):
            return physical_instance_size(fields,payload)

def scan_words(shape: Shape) -> Nat:
    match shape:
        case S(fields,payload,sealed):
            return instance_fields_count(fields,size(shape))

def operations(shape: Shape, attempts: List[Bool]) -> Shape:
    match attempts:
        case Nil():
            return shape
        case Cons(reserving,rest):
            return operations(reserve(shape) if reserving else seal(shape),rest)
