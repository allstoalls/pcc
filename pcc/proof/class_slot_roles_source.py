"""Native class ordinal roles and ordinary instance count geometry.

The class slice takes nonnegative clamped counts. Bases are counted
role 2 and ordinary class deallocation returns their reference owners.
MRO, methods and cached __del__ are borrowed/update-only role 3;
ordinary class deallocation frees their raw buffers, not their targets.
Attrs and metaclass are role 1 counted owners; ordinary deallocation
releases attrs and consumes metaclass via the graph transaction.
A missing raw array yields no visited slot, even though ordinals count.

The ordinary instance layout has a class owner, declared fields,
one reserved backing owner and optionally one appended builtin payload
owner. The constructor-size identity excludes clamping/overflow,
arbitrary extension and exotic layouts. The terminal nonresurrected
instance releases fields, the reserved owner, an existing payload,
and class last. This models source offset/role selection and count
geometry; it does not certify all dynamic class-layout mutation,
allocator success, arbitrary C API or user finalizer semantics.
"""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Just, Maybe, Nothing, monus
from pcc.proof.runtime import Bool, Nat, nonneg

def class_slot(owner: Nat,bases: Nat,mro: Nat,methods: Nat,
        base_mapped: Bool,mro_mapped: Bool,method_mapped: Bool,
        nb: Nat,nm: Nat,nf: Nat,i: Nat) -> Maybe[Slot]:
    if i<nb:
        return Just(Field(At(bases,i*8),nonneg(2))) if base_mapped else Nothing()
    if i<nb+nm:
        return Just(Field(At(mro,(i-nb)*8),nonneg(3))) if mro_mapped else Nothing()
    if i<nb+nm+nf:
        return Just(Field(At(methods,(i-nb-nm)*24+8),nonneg(3))) if method_mapped else Nothing()
    if i==nb+nm+nf:
        return Just(Field(At(owner,96),nonneg(3)))
    if i==nb+nm+nf+1:
        return Just(Field(At(owner,104),nonneg(1)))
    return Just(Field(At(owner,112),nonneg(1)))

def class_total(nb: Nat,nm: Nat,nf: Nat) -> Nat:
    return nb+nm+nf+3

def physical_instance_size(fields: Nat,payload: Bool) -> Nat:
    return 24+8*(fields+1+(1 if payload else 0))

def instance_fields_count(fields: Nat,size: Nat) -> Nat:
    words=monus(size,24)//8
    return fields+1 if words<fields+1 else words
