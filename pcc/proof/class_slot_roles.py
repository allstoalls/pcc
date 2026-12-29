"""Class counted/borrowed slot roles and ordinary instance geometry."""
from __future__ import annotations
from pcc.proof.class_slot_roles_source import class_slot, class_total, instance_fields_count, physical_instance_size
from pcc.proof.core_slot_slices_source import instance_slot
from pcc.proof.division import division, mod_less
from pcc.proof.arithmetic import nat_eq_refl, nat_eq_of_eq
from pcc.proof.collector_refinement import differ, true_is_false
from pcc.proof.loops import known
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Eq, Inl, Inr, Just, Nothing, Refl, absurd, monus
from pcc.proof.runtime import Bool, Nat, impossible, linear, nonneg, rewrite, suc


def base_slot(owner: Nat,bases: Nat,mro: Nat,methods: Nat,nb: Nat,nm: Nat,nf: Nat,
        mapped_mro: Bool,mapped_methods: Bool,i: Nat,inside: Eq[i<nb,True]) -> Eq[
        class_slot(owner,bases,mro,methods,True,mapped_mro,mapped_methods,nb,nm,nf,i),
        Just(Field(At(bases,i*8),nonneg(2)))]:
    return rewrite(inside,Refl())


def omitted_base_slot(owner: Nat,bases: Nat,mro: Nat,methods: Nat,nb: Nat,nm: Nat,nf: Nat,
        mapped_mro: Bool,mapped_methods: Bool,i: Nat,inside: Eq[i<nb,True]) -> Eq[
        class_slot(owner,bases,mro,methods,False,mapped_mro,mapped_methods,nb,nm,nf,i),Nothing[Slot]()]:
    return rewrite(inside,Refl())


def mro_slot(owner: Nat,bases: Nat,mro: Nat,methods: Nat,nb: Nat,nm: Nat,nf: Nat,
        mapped_bases: Bool,mapped_methods: Bool,j: Nat,inside: Eq[j<nm,True]) -> Eq[
        class_slot(owner,bases,mro,methods,mapped_bases,True,mapped_methods,nb,nm,nf,nb+j),
        Just(Field(At(mro,j*8),nonneg(3)))]:
    first: Eq[nb+j<nb,False]=linear()
    second: Eq[nb+j<nb+nm,True]=linear(inside)
    offset: Eq[nb+j-nb,j]=linear()
    return rewrite(first,rewrite(second,rewrite(offset,Refl())))


def method_slot(owner: Nat,bases: Nat,mro: Nat,methods: Nat,nb: Nat,nm: Nat,nf: Nat,
        mapped_bases: Bool,mapped_mro: Bool,j: Nat,inside: Eq[j<nf,True]) -> Eq[
        class_slot(owner,bases,mro,methods,mapped_bases,mapped_mro,True,nb,nm,nf,nb+nm+j),
        Just(Field(At(methods,j*24+8),nonneg(3)))]:
    first: Eq[nb+nm+j<nb,False]=linear()
    second: Eq[nb+nm+j<nb+nm,False]=linear()
    third: Eq[nb+nm+j<nb+nm+nf,True]=linear(inside)
    offset: Eq[nb+nm+j-nb-nm,j]=linear()
    return rewrite(first,rewrite(second,rewrite(third,rewrite(offset,Refl()))))


def finalizer_cache_is_borrowed(owner: Nat,bases: Nat,mro: Nat,methods: Nat,nb: Nat,nm: Nat,nf: Nat,
        bm: Bool,mm: Bool,fm: Bool) -> Eq[
        class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,nb+nm+nf),
        Just(Field(At(owner,96),nonneg(3)))]:
    a: Eq[nb+nm+nf<nb,False]=linear()
    b: Eq[nb+nm+nf<nb+nm,False]=linear()
    c: Eq[nb+nm+nf<nb+nm+nf,False]=linear()
    d: Eq[nb+nm+nf==nb+nm+nf,True]=nat_eq_refl(nb+nm+nf)
    return rewrite(a,rewrite(b,rewrite(c,rewrite(d,Refl()))))


def attrs_are_owned(owner: Nat,bases: Nat,mro: Nat,methods: Nat,nb: Nat,nm: Nat,nf: Nat,
        bm: Bool,mm: Bool,fm: Bool) -> Eq[
        class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,nb+nm+nf+1),
        Just(Field(At(owner,104),nonneg(1)))]:
    a: Eq[nb+nm+nf+1<nb,False]=linear()
    b: Eq[nb+nm+nf+1<nb+nm,False]=linear()
    c: Eq[nb+nm+nf+1<nb+nm+nf,False]=linear()
    d: Eq[nb+nm+nf+1==nb+nm+nf,False]=differ(nb+nm+nf+1,nb+nm+nf,lambda eq:linear(eq))
    e: Eq[nb+nm+nf+1==nb+nm+nf+1,True]=nat_eq_refl(nb+nm+nf+1)
    return rewrite(a,rewrite(b,rewrite(c,rewrite(d,rewrite(e,Refl())))))


def metaclass_is_owned(owner: Nat,bases: Nat,mro: Nat,methods: Nat,nb: Nat,nm: Nat,nf: Nat,
        bm: Bool,mm: Bool,fm: Bool) -> Eq[
        class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,nb+nm+nf+2),
        Just(Field(At(owner,112),nonneg(1)))]:
    a: Eq[nb+nm+nf+2<nb,False]=linear()
    b: Eq[nb+nm+nf+2<nb+nm,False]=linear()
    c: Eq[nb+nm+nf+2<nb+nm+nf,False]=linear()
    d: Eq[nb+nm+nf+2==nb+nm+nf,False]=differ(nb+nm+nf+2,nb+nm+nf,lambda eq:linear(eq))
    e: Eq[nb+nm+nf+2==nb+nm+nf+1,False]=differ(nb+nm+nf+2,nb+nm+nf+1,lambda eq:linear(eq))
    return rewrite(a,rewrite(b,rewrite(c,rewrite(d,rewrite(e,Refl())))))


def metaclass_is_last(nb: Nat,nm: Nat,nf: Nat) -> Eq[
        nb+nm+nf+2+1,class_total(nb,nm,nf)]:
    return linear()


def physical_size_counts(fields: Nat,payload: Bool) -> Eq[
        instance_fields_count(fields,physical_instance_size(fields,payload)),
        fields+1+(1 if payload else 0)]:
    count=fields+1+(1 if payload else 0)
    size=physical_instance_size(fields,payload)
    exact: Eq[monus(size,24),count*8]=linear()
    parts=division(count*8,8,Refl())
    rem=mod_less(count*8,8,Refl())
    quotient: Eq[(count*8)//8,count]=linear(parts,rem)
    enough: Eq[count<fields+1,False]=linear()
    return rewrite(exact,rewrite(quotient,rewrite(enough,Refl())))


def reserved_instance_owner(owner: Nat,fields: Nat) -> Eq[
        instance_slot(owner,fields+1),Just(Field(At(owner,24+fields*8),nonneg(1)))]:
    return Refl()


def optional_payload_owner(owner: Nat,fields: Nat) -> Eq[
        instance_slot(owner,fields+2),Just(Field(At(owner,24+(fields+1)*8),nonneg(1)))]:
    return Refl()


def ordinary_instance_release_covers_every_physical_field(fields: Nat,payload: Bool,i: Nat,
        inside: Eq[i<fields+1+(1 if payload else 0),True]) -> Eq[
        i<fields or i==fields or (payload and i==fields+1),True]:
    match known(i<fields):
        case Inl(declared):
            return rewrite(declared,Refl())
        case Inr(not_declared):
            match known(i==fields):
                case Inl(reserved):
                    return rewrite(not_declared,rewrite(reserved,Refl()))
                case Inr(not_reserved):
                    below: Eq[fields<=i,True]=linear(not_declared)
                    match known(fields<i):
                        case Inr(not_next):
                            same: Eq[i,fields]=linear(below,not_next)
                            return absurd(true_is_false(i==fields,nat_eq_of_eq(i,fields,same),not_reserved))
                        case Inl(next):
                            match payload:
                                case False:
                                    beyond: Eq[i<fields+1,False]=linear(next)
                                    return absurd(true_is_false(i<fields+1,inside,beyond))
                                case True:
                                    last: Eq[i,fields+1]=linear(inside,next)
                                    return rewrite(not_declared,rewrite(not_reserved,rewrite(nat_eq_of_eq(i,fields+1,last),Refl())))
