"""Class and admitted descriptor owned words belong to their owner block.

Only the class's attrs/metaclass words participate in clearing; metadata
arrays are different roles. Accepted descriptive and counted descriptors
identify pointer words inside the admitted object extent.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,linear,impossible
from pcc.proof.prelude import Eq,Refl,Maybe,Just,Nothing,And,Both,Inl,Inr,cong,sym,trans,subst
from pcc.proof.core_slot_slices_source import trace
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.class_slot_roles_source import class_slot,class_total
from pcc.proof.gc_class_owned_addresses import class_before_owned,class_attrs_word,class_meta_word,class_owned_unique
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,owned_addresses,AddressesOnce
from pcc.proof.gc_slot_ordinal_freshness import owned_at
from pcc.proof.gc_list_storage_identity import Inline
from pcc.proof.gc_single_backing_global_freshness import Within
from pcc.proof.gc_owned_trace_footprint import footprint_within,word_block
from pcc.proof.gc_counted_descriptor_owned_addresses import Shape,counted_slot,start,total,counted_owned_unique
from pcc.proof.gc_described_owned_addresses import describe_ordinal,described_full_trace,admitted_described_unique
from pcc.proof.described_repeated_slots_source import described_total,described_visit
from pcc.proof.described_repeated_slots import AdmittedGeometry


def class_member(owner:Nat,bases:Nat,mro:Nat,methods:Nat,bm:Bool,mm:Bool,fm:Bool,
        nb:Nat,nm:Nat,nf:Nat,i:Nat,b:Nat,o:Nat,bound:Eq[i<class_total(nb,nm,nf),True],
        e:Eq[owned_at(class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i)),Just(Word(b,o))])->Eq[b,owner]:
    match look(i<nb+nm+nf+1):
        case Inl(early):
            absent:Eq[Nothing[WordAddress](),Just(Word(b,o))]=trans(sym(class_before_owned(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i,early)),e)
            return impossible(absent)
        case Inr(late):
            match look(i<nb+nm+nf+2):
                case Inl(attr):
                    pos:Eq[i,nb+nm+nf+1]=linear(late,attr)
                    actual=trans(sym(class_attrs_word(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf)),
                        trans(sym(cong(lambda p:owned_at(class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,p)),pos)),e))
                    return sym(cong(word_block,actual))
                case Inr(meta):
                    pos:Eq[i,nb+nm+nf+2]=linear(bound,meta)
                    actual=trans(sym(class_meta_word(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf)),
                        trans(sym(cong(lambda p:owned_at(class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,p)),pos)),e))
                    return sym(cong(word_block,actual))


def class_footprint(owner:Nat,bases:Nat,mro:Nat,methods:Nat,bm:Bool,mm:Bool,fm:Bool,nb:Nat,nm:Nat,nf:Nat)->And[
        AddressesOnce(owned_addresses(trace(lambda i:class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i),0,class_total(nb,nm,nf)))),
        Within(Inline(owner),owned_addresses(trace(lambda i:class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i),0,class_total(nb,nm,nf))))]:
    return Both(class_owned_unique(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf),
        footprint_within(lambda i:class_slot(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i),Inline(owner),class_total(nb,nm,nf),
            lambda i:lambda b:lambda o:lambda bound:lambda e:class_member(owner,bases,mro,methods,bm,mm,fm,nb,nm,nf,i,b,o,bound,e)))


def counted_member(shape:Shape,owner:Nat,real:Fn[Nat,Bool],i:Nat,b:Nat,o:Nat,
        e:Eq[owned_at(counted_slot(shape,owner,real,i)),Just(Word(b,o))])->Eq[b,owner]:
    match look(real(i)):
        case Inl(yes):
            same:Eq[owned_at(counted_slot(shape,owner,real,i)),Just(Word(owner,start(shape)+8*i))]=cong(owned_at,branch(yes,Refl()))
            return sym(cong(word_block,trans(sym(same),e)))
        case Inr(no):
            absent:Eq[Nothing[WordAddress](),Just(Word(b,o))]=trans(sym(cong(owned_at,otherwise(no,Refl()))),e)
            return impossible(absent)


def counted_footprint(shape:Shape,owner:Nat,real:Fn[Nat,Bool],elements:Nat)->And[
        AddressesOnce(owned_addresses(trace(lambda i:counted_slot(shape,owner,real,i),0,total(shape,elements)))),
        Within(Inline(owner),owned_addresses(trace(lambda i:counted_slot(shape,owner,real,i),0,total(shape,elements))))]:
    return Both(counted_owned_unique(shape,owner,real,elements),
        footprint_within(lambda i:counted_slot(shape,owner,real,i),Inline(owner),total(shape,elements),
            lambda i:lambda b:lambda o:lambda bound:lambda e:counted_member(shape,owner,real,i,b,o,e)))


def described_member(read:Fn[Nat,Nat],owner:Nat,prefix:Nat,stride:Nat,fixed_refs:Nat,element_refs:Nat,i:Nat,b:Nat,o:Nat,
        e:Eq[owned_at(describe_ordinal(read,owner,prefix,stride,fixed_refs,element_refs,i)),Just(Word(b,o))])->Eq[b,owner]:
    return sym(cong(word_block,e))


def described_footprint(read:Fn[Nat,Nat],owner:Nat,descriptor_bytes:Nat,prefix:Nat,stride:Nat,fixed_refs:Nat,element_refs:Nat,
        repeats:Nat,geometry:AdmittedGeometry[read,descriptor_bytes,prefix,stride,fixed_refs,element_refs,repeats])->And[
        AddressesOnce(owned_addresses(described_visit(read,owner,prefix,stride,fixed_refs,element_refs,repeats,0,described_total(fixed_refs,element_refs,repeats)))),
        Within(Inline(owner),owned_addresses(described_visit(read,owner,prefix,stride,fixed_refs,element_refs,repeats,0,described_total(fixed_refs,element_refs,repeats))))]:
    n=described_total(fixed_refs,element_refs,repeats)
    same=described_full_trace(read,owner,prefix,stride,fixed_refs,element_refs,repeats,0,n,linear())
    return Both(admitted_described_unique(read,owner,descriptor_bytes,prefix,stride,fixed_refs,element_refs,repeats,geometry),
        subst(lambda xs:Within(Inline(owner),owned_addresses(xs)),sym(same),
            footprint_within(lambda i:describe_ordinal(read,owner,prefix,stride,fixed_refs,element_refs,i),Inline(owner),n,
                lambda i:lambda b:lambda o:lambda bound:lambda e:described_member(read,owner,prefix,stride,fixed_refs,element_refs,i,b,o,e))))
