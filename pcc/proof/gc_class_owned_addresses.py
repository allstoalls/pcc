"""Class scan role-one geometry: attrs and metaclass, both in the owner.

Raw bases have role two and MRO/method/finalizer metadata has role
three. Only the last two physical owner words may be cleared as
owned slots. Source ordinal bounds and role classification are used
rather than assuming every class pointer array is distinct.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,Maybe,Just,Nothing,Inl,Inr,Empty,cong,sym,trans
from pcc.proof.arithmetic import nat_eq_of_eq
from pcc.proof.memory import Slot
from pcc.proof.collector_refinement import look
from pcc.proof.class_slot_roles_source import class_slot,class_total
from pcc.proof.class_slot_roles import attrs_are_owned,metaclass_is_owned
from pcc.proof.core_slot_slices_source import trace
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,owned_addresses,AddressesOnce
from pcc.proof.gc_slot_ordinal_freshness import owned_at,NoAlias,distinct_actual_trace
from pcc.proof.gc_core_owned_addresses import offset_of


def class_before_owned(owner:Nat,bases:Nat,mro:Nat,methods:Nat,bm:Bool,mm:Bool,fm:Bool,
        nb:Nat,nm:Nat,nf:Nat,i:Nat,early:Eq[i<nb+nm+nf+1,True])->Eq[
        owned_at(class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i)),Nothing[WordAddress]()]:
    match look(i<nb):
        case Inl(first):
            match bm:
                case True:return rewrite(first,Refl())
                case False:return rewrite(first,Refl())
        case Inr(no_first):
            match look(i<nb+nm):
                case Inl(second):
                    match mm:
                        case True:return rewrite(no_first,rewrite(second,Refl()))
                        case False:return rewrite(no_first,rewrite(second,Refl()))
                case Inr(no_second):
                    match look(i<nb+nm+nf):
                        case Inl(third):
                            match fm:
                                case True:return rewrite(no_first,rewrite(no_second,rewrite(third,Refl())))
                                case False:return rewrite(no_first,rewrite(no_second,rewrite(third,Refl())))
                        case Inr(no_third):
                            last:Eq[i==nb+nm+nf,True]=nat_eq_of_eq(i,nb+nm+nf,linear(early,no_third))
                            return rewrite(no_first,rewrite(no_second,rewrite(no_third,rewrite(last,Refl()))))


def class_attrs_word(owner:Nat,bases:Nat,mro:Nat,methods:Nat,bm:Bool,mm:Bool,fm:Bool,nb:Nat,nm:Nat,nf:Nat)->Eq[
        owned_at(class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,nb+nm+nf+1)),Just(Word(owner,104))]:
    return cong(owned_at,attrs_are_owned(owner,bases,mro,methods,nb,nm,nf,bm,mm,fm))


def class_meta_word(owner:Nat,bases:Nat,mro:Nat,methods:Nat,bm:Bool,mm:Bool,fm:Bool,nb:Nat,nm:Nat,nf:Nat)->Eq[
        owned_at(class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,nb+nm+nf+2)),Just(Word(owner,112))]:
    return cong(owned_at,metaclass_is_owned(owner,bases,mro,methods,nb,nm,nf,bm,mm,fm))


def class_no_alias(owner:Nat,bases:Nat,mro:Nat,methods:Nat,bm:Bool,mm:Bool,fm:Bool,
        nb:Nat,nm:Nat,nf:Nat,i:Nat,j:Nat,b:Nat,o:Nat,less:Eq[i<j,True],bound:Eq[j<class_total(nb,nm,nf),True],
        first:Eq[owned_at(class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i)),Just(Word(b,o))],
        second:Eq[owned_at(class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,j)),Just(Word(b,o))])->Empty:
    match look(i<nb+nm+nf+1):
        case Inl(early):
            none:Eq[Nothing[WordAddress](),Just(Word(b,o))]=trans(sym(class_before_owned(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i,early)),first)
            return impossible(none)
        case Inr(late):
            pos_i:Eq[i,nb+nm+nf+1]=linear(late,less,bound)
            pos_j:Eq[j,nb+nm+nf+2]=linear(late,less,bound)
            one:Eq[104,o]=cong(offset_of,trans(sym(class_attrs_word(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf)),
                trans(sym(cong(lambda p:owned_at(class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,p)),pos_i)),first)))
            two:Eq[112,o]=cong(offset_of,trans(sym(class_meta_word(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf)),
                trans(sym(cong(lambda p:owned_at(class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,p)),pos_j)),second)))
            return linear(one,two)


def class_owned_unique(owner:Nat,bases:Nat,mro:Nat,methods:Nat,bm:Bool,mm:Bool,fm:Bool,nb:Nat,nm:Nat,nf:Nat)->AddressesOnce(
        owned_addresses(trace(lambda i:class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i),0,class_total(nb,nm,nf)))):
    return distinct_actual_trace(lambda i:class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i),class_total(nb,nm,nf),0,
        class_total(nb,nm,nf),linear(),lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda one:lambda two:
            class_no_alias(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i,j,b,o,less,bound,one,two))
