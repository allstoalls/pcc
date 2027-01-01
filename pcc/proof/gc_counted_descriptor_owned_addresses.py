"""Source-generated version-two counted descriptor slot geometry.

The compiler's fixed objects have adjacent counted words after raw
words. Functional arrays have an eight-byte element and one owned
word per element; text has a scalar byte element and no references.
The GC visitor ignores null/constant words, but every reported
address is unique and inside the allocation extent.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg,linear,impossible
from pcc.proof.prelude import Eq,Refl,Maybe,Just,Nothing,Inl,Inr,cong,sym,trans
from pcc.proof.memory import At,Field,Slot
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.core_slot_slices_source import trace
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,AddressesOnce,owned_addresses
from pcc.proof.gc_slot_ordinal_freshness import owned_at,NoAlias,distinct_actual_trace
from pcc.proof.gc_core_owned_addresses import offset_of


class Shape(Data):pass

@dataclass(frozen=True)
class Fixed(Shape):
    raw:Nat
    slots:Nat

@dataclass(frozen=True)
class PointerArray(Shape):pass

@dataclass(frozen=True)
class ScalarText(Shape):pass


def start(shape:Shape)->Nat:
    match shape:
        case Fixed(raw,_):return 32+8*raw
        case _:return 32


def prefix(shape:Shape)->Nat:
    match shape:
        case Fixed(raw,slots):return 32+8*(raw+slots)
        case _:return 32


def stride(shape:Shape)->Nat:
    match shape:
        case Fixed(_,_):return 0
        case PointerArray():return 8
        case ScalarText():return 1


def extent(shape:Shape,elements:Nat)->Nat:
    return prefix(shape)+stride(shape)*elements


def total(shape:Shape,elements:Nat)->Nat:
    match shape:
        case Fixed(_,slots):return slots
        case PointerArray():return elements
        case ScalarText():return 0


def slot_end(shape:Shape,elements:Nat,i:Nat,inside:Eq[i<total(shape,elements),True])->Eq[
        start(shape)+8*i+8<=extent(shape,elements),True]:
    match shape:
        case Fixed(raw,slots):return linear(inside)
        case PointerArray():return linear(inside)
        case ScalarText():return impossible(inside)


def counted_slot(shape:Shape,owner:Nat,real:Fn[Nat,Bool],i:Nat)->Maybe[Slot]:
    return Just(Field(At(owner,start(shape)+8*i),nonneg(1))) if real(i) else Nothing()


def counted_offset(shape:Shape,owner:Nat,real:Fn[Nat,Bool],i:Nat,b:Nat,o:Nat,
        e:Eq[owned_at(counted_slot(shape,owner,real,i)),Just(Word(b,o))])->Eq[start(shape)+8*i,o]:
    match look(real(i)):
        case Inl(yes):return cong(offset_of,trans(sym(cong(owned_at,branch(yes,Refl()))),e))
        case Inr(no):
            absent:Eq[Nothing[WordAddress](),Just(Word(b,o))]=trans(sym(cong(owned_at,otherwise(no,Refl()))),e)
            return impossible(absent)


def counted_injective(shape:Shape,owner:Nat,real:Fn[Nat,Bool],elements:Nat)->NoAlias(
        lambda i:counted_slot(shape,owner,real,i),total(shape,elements)):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:linear(less,
        counted_offset(shape,owner,real,i,b,o,a),counted_offset(shape,owner,real,j,b,o,c))


def counted_owned_unique(shape:Shape,owner:Nat,real:Fn[Nat,Bool],elements:Nat)->AddressesOnce(
        owned_addresses(trace(lambda i:counted_slot(shape,owner,real,i),0,total(shape,elements)))):
    n=total(shape,elements)
    return distinct_actual_trace(lambda i:counted_slot(shape,owner,real,i),n,0,n,linear(),counted_injective(shape,owner,real,elements))


def admitted_extent_safe(shape:Shape,elements:Nat,element_limit:Eq[elements<=281474976710656,True],
        prefix_signed:Eq[prefix(shape)<=9223372036854775807,True])->Eq[extent(shape,elements)<=9223372036854775807,True]:
    match shape:
        case Fixed(_,_):return linear(prefix_signed)
        case PointerArray():return linear(element_limit)
        case ScalarText():return linear(element_limit)
