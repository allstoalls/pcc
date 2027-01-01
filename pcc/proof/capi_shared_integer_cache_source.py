"""Shared integer address CAS and completion.

A winning raw cache slot first owns one counted reference and is not
yet immortal. No caller returns its C address until it has set or seen
immortality. A losing allocation is still private, mortal and released
once. Its identity is distinct from the existing live cache object.
The source CAS is a strong acquire-release operation; initialization
visibility, successful registration, fresh object identity, and valid
caller ownership are the explicit admission conditions.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data
from pcc.proof.prelude import Maybe,Nothing,Just

class Slot(Data):pass

@dataclass(frozen=True)
class Empty(Slot):pass

@dataclass(frozen=True)
class Occupied(Slot):
    obj:Nat
    permanent:Bool

class Attempt(Data):pass

@dataclass(frozen=True)
class Answer(Attempt):
    slot:Slot
    chosen:Nat
    transfer:Nat
    release:Nat

def publish(slot:Slot,candidate:Nat)->Attempt:
    match slot:
        case Empty():return Answer(Occupied(candidate,False),candidate,1,0)
        case Occupied(obj,permanent):return Answer(slot,obj,0,1)

def finish(slot:Slot)->Slot:
    match slot:
        case Empty():return slot
        case Occupied(obj,_):return Occupied(obj,True)

def returned(slot:Slot)->Maybe[Nat]:
    match slot:
        case Empty():return Nothing()
        case Occupied(obj,permanent):return Just(obj) if permanent else Nothing()

def cache_credit(slot:Slot)->Nat:
    match slot:
        case Empty():return 0
        case Occupied(_,_):return 1

def counted_credit(slot:Slot)->Nat:
    match slot:
        case Empty():return 0
        case Occupied(_,permanent):return 0 if permanent else 1
