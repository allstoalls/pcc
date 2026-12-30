"""Finalizer method ownership after borrowing the actual class table.

Classifier, managed retain, finalized claim and temporary self owner are
inside the graph lease. The class writer cannot retire the borrowed owner
until it obtains that lease; after release the callback's owner remains
through invocation and unraisable reporting. Raw code is not an object.
The outer scope is released before Python runs; the terminal reference is
returned without recursive deallocation, restoring DEALLOCATING only for
an enclosing terminal release with no resurrection owner. Independent flag
bits survive masked atomic updates. Existing graph admission, caller object
and class ownership, raw-pointer classification and refcount semantics are
premises. This is the user-instance finalizer branch, not all C finalizers
or unrelated borrowed class lookups.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Nat
from pcc.proof.prelude import Maybe,Just,Nothing

class Header(Data):
    pass
@dataclass(frozen=True)
class H(Header):
    finalized:Bool
    dying:Bool
    others:Nat

def mark(h:Header)->Header:
    match h:
        case H(f,d,o): return H(True,d,o)

def revive(h:Header)->Header:
    match h:
        case H(f,d,o): return H(f,False,o)

def finish_header(h:Header,was_dying:Bool,resurrected:Bool)->Header:
    match h:
        case H(f,d,o): return H(f,True,o) if was_dying and not resurrected else h

class Owners(Data):
    pass
@dataclass(frozen=True)
class O(Owners):
    lease:Bool
    managed:Bool
    class_owner:Bool
    method_hold:Bool
    self_hold:Bool
    marked:Bool

def begin(managed:Bool,already_finalized:Bool)->Maybe[Owners]:
    return Nothing() if already_finalized else Just(O(True,managed,managed,False,False,False))

def claim(s:Owners)->Maybe[Owners]:
    match s:
        case O(l,m,c,h,o,f):
            return Just(O(l,m,c,m,True,True)) if l and not f and (not m or c) else Nothing()

def class_replace(s:Owners)->Owners:
    match s:
        case O(l,m,c,h,o,f): return s if l else O(False,m,False,h,o,f)

def unlock(s:Owners)->Owners:
    match s:
        case O(l,m,c,h,o,f): return O(False,m,c,h,o,f)

def can_invoke(s:Owners)->Bool:
    match s:
        case O(l,m,c,h,o,f): return not l and o and f and (not m or h)

def method_credits(s:Owners)->Nat:
    match s:
        case O(l,m,c,h,o,f): return (1 if c else 0)+(1 if h else 0)

def release_method(s:Owners)->Owners:
    match s:
        case O(l,m,c,h,o,f): return O(l,m,c,False,o,f)

def release_self(s:Owners)->Owners:
    match s:
        case O(l,m,c,h,o,f): return O(l,m,c,h,False,f)
