"""A source-admitted described layout has no duplicate owned-slot address.

The real descriptor validator checks increasing fixed and repeated
offset tables and the geometry of each repeated element. Its existing
disjointness theorem yields ordinal injection; the actual descriptor
visitor's complete trace therefore supplies AddressesOnce without a
separate physical-slot uniqueness assumption.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,nonneg,linear,rewrite,suc
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Just,cong,trans,sym
from pcc.proof.integer import pos
from pcc.proof.memory import At,Field,Slot
from pcc.proof.core_slot_slices_source import trace
from pcc.proof.described_repeated_slots_source import described_descriptor_ok,described_total,described_offset,described_visit
from pcc.proof.described_repeated_slots import AdmittedGeometry,admitted_geometry,admitted_indices_disjoint
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,AddressesOnce,owned_addresses
from pcc.proof.gc_slot_ordinal_freshness import owned_at,NoAlias,distinct_actual_trace
from pcc.proof.gc_core_owned_addresses import offset_of


def describe_ordinal(read:Fn[Nat,Nat],owner:Nat,prefix:Nat,stride:Nat,fixed_refs:Nat,element_refs:Nat,i:Nat)->Maybe[Slot]:
    return Just(Field(At(owner,described_offset(read,prefix,stride,fixed_refs,element_refs,i)),nonneg(1)))


def described_full_trace(read:Fn[Nat,Nat],owner:Nat,prefix:Nat,stride:Nat,fixed_refs:Nat,element_refs:Nat,repeats:Nat,
        start:Nat,count:Nat,fits:Eq[start+count<=described_total(fixed_refs,element_refs,repeats),True])->Eq[
        described_visit(read,owner,prefix,stride,fixed_refs,element_refs,repeats,start,count),
        trace(lambda i:describe_ordinal(read,owner,prefix,stride,fixed_refs,element_refs,i),start,count)]:
    match count:
        case 0:return Refl()
        case _:
            inside:Eq[start<described_total(fixed_refs,element_refs,repeats),True]=linear(fits)
            return rewrite(inside,cong(lambda rest:Cons(Field(At(owner,described_offset(read,prefix,stride,fixed_refs,element_refs,start)),nonneg(1)),rest),
                described_full_trace(read,owner,prefix,stride,fixed_refs,element_refs,repeats,suc(start),count-1,linear(fits))))


def described_injective(read:Fn[Nat,Nat],owner:Nat,descriptor_bytes:Nat,prefix:Nat,stride:Nat,fixed_refs:Nat,
        element_refs:Nat,repeats:Nat,geometry:AdmittedGeometry[read,descriptor_bytes,prefix,stride,fixed_refs,element_refs,repeats])->NoAlias(
            lambda i:describe_ordinal(read,owner,prefix,stride,fixed_refs,element_refs,i),described_total(fixed_refs,element_refs,repeats)):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:linear(
        admitted_indices_disjoint(read,descriptor_bytes,prefix,stride,fixed_refs,element_refs,repeats,geometry,i,j,less,bound),
        cong(offset_of,a),cong(offset_of,c))


def admitted_described_unique(read:Fn[Nat,Nat],owner:Nat,descriptor_bytes:Nat,prefix:Nat,stride:Nat,fixed_refs:Nat,
        element_refs:Nat,repeats:Nat,geometry:AdmittedGeometry[read,descriptor_bytes,prefix,stride,fixed_refs,element_refs,repeats])->AddressesOnce(
            owned_addresses(described_visit(read,owner,prefix,stride,fixed_refs,element_refs,repeats,0,described_total(fixed_refs,element_refs,repeats)))):
    n=described_total(fixed_refs,element_refs,repeats)
    same=described_full_trace(read,owner,prefix,stride,fixed_refs,element_refs,repeats,0,n,linear())
    return rewrite(same,distinct_actual_trace(lambda i:describe_ordinal(read,owner,prefix,stride,fixed_refs,element_refs,i),
        n,0,n,linear(),described_injective(read,owner,descriptor_bytes,prefix,stride,fixed_refs,element_refs,repeats,geometry)))


def accepted_descriptor_owned_unique(read:Fn[Nat,Int],owner:Nat,missing:Bool,descriptor_bytes:Int,version:Int,prefix:Int,
        stride:Int,fixed_refs:Int,element_refs:Int,repeats:Int,
        i64_prefix:Eq[pos(prefix)<=9223372036854775807,True],
        accepted:Eq[described_descriptor_ok(missing,descriptor_bytes,version,prefix,stride,fixed_refs,element_refs,repeats,read),True])->AddressesOnce(
            owned_addresses(described_visit(lambda address:pos(read(address)),owner,pos(prefix),pos(stride),pos(fixed_refs),pos(element_refs),pos(repeats),
                0,described_total(pos(fixed_refs),pos(element_refs),pos(repeats))))):
    return admitted_described_unique(lambda address:pos(read(address)),owner,pos(descriptor_bytes),pos(prefix),pos(stride),
        pos(fixed_refs),pos(element_refs),pos(repeats),admitted_geometry(read,missing,descriptor_bytes,version,prefix,stride,fixed_refs,element_refs,repeats,i64_prefix,accepted))
