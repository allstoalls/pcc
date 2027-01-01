"""Normalize the new single-allocation dictionary tables for GC clearing.

The entries pointer is an interior pointer into the sole raw index/generation/
entries backing. Its key/value addresses must be expressed in that backing
identity, not a second fictitious allocation identity. Shared empty tables
contain no owned entry addresses at all (but the tombstone's two physical
positions are still examined). Backing publication/lock admission and actual
layout/entry reads remain the source witnesses.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,Maybe,Just,Nothing,Nil,List,Inl,Inr,Empty,trans,sym,cong
from pcc.proof.division import division,mod_less
from pcc.proof.memory import At,Field,Slot,advance,Ptr
from pcc.proof.collector_refinement import look
from pcc.proof.core_slot_slices_source import trace,dict_slot
from pcc.proof.gc_core_owned_addresses import dictionary_offset,dict_offsets_distinct,offset_of
from pcc.proof.gc_slot_ordinal_freshness import owned_at,NoAlias,distinct_actual_trace
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,owned_addresses,AddressesOnce
from pcc.proof.gc_owned_trace_footprint import footprint_within,word_block
from pcc.proof.gc_list_storage_identity import Inline,External
from pcc.proof.gc_single_backing_global_freshness import Within
from pcc.proof.dict_tables_source import entries_at,room_of,shared_used,shared_entry
from pcc.proof.dict_tables import an_entry,one_piece


def combined_dict_slot(backing:Nat,capacity:Nat,mapped:Bool,present:Fn[Nat,Bool],i:Nat)->Maybe[Slot]:
    return Just(Field(At(backing,entries_at(capacity)+dictionary_offset(i)),nonneg(1))) if mapped and present(i//2) else Nothing()


def interior_entries(backing:Nat,capacity:Nat)->Ptr:
    return At(backing,entries_at(capacity))


def same_dict_address(backing:Nat,capacity:Nat,i:Nat)->Eq[
        advance(interior_entries(backing,capacity),dictionary_offset(i)),At(backing,entries_at(capacity)+dictionary_offset(i))]:
    return Refl()


def actual_offset(backing:Nat,capacity:Nat,mapped:Bool,present:Fn[Nat,Bool],i:Nat,b:Nat,o:Nat,
        e:Eq[owned_at(combined_dict_slot(backing,capacity,mapped,present,i)),Just(Word(b,o))])->Eq[
            entries_at(capacity)+dictionary_offset(i),o]:
    match look(mapped and present(i//2)):
        case Inl(yes):
            same:Eq[owned_at(combined_dict_slot(backing,capacity,mapped,present,i)),Just(Word(backing,entries_at(capacity)+dictionary_offset(i)))]=rewrite(yes,Refl())
            return cong(offset_of,trans(sym(same),e))
        case Inr(no):
            none:Eq[owned_at(combined_dict_slot(backing,capacity,mapped,present,i)),Nothing[WordAddress]()]=rewrite(no,Refl())
            absent:Eq[Nothing[WordAddress](),Just(Word(b,o))]=trans(sym(none),e)
            return impossible(absent)


def combined_injective(backing:Nat,capacity:Nat,mapped:Bool,present:Fn[Nat,Bool],n:Nat)->NoAlias(
        lambda i:combined_dict_slot(backing,capacity,mapped,present,i),n):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:dict_offsets_distinct(i,j,less,
        linear(actual_offset(backing,capacity,mapped,present,i,b,o,a),actual_offset(backing,capacity,mapped,present,j,b,o,c)))


def combined_unique(backing:Nat,capacity:Nat,mapped:Bool,present:Fn[Nat,Bool],n:Nat)->AddressesOnce(
        owned_addresses(trace(lambda i:combined_dict_slot(backing,capacity,mapped,present,i),0,n))):
    return distinct_actual_trace(lambda i:combined_dict_slot(backing,capacity,mapped,present,i),n,0,n,linear(),
        combined_injective(backing,capacity,mapped,present,n))


def combined_member(backing:Nat,capacity:Nat,mapped:Bool,present:Fn[Nat,Bool],i:Nat,b:Nat,o:Nat,
        e:Eq[owned_at(combined_dict_slot(backing,capacity,mapped,present,i)),Just(Word(b,o))])->Eq[b,backing]:
    match look(mapped and present(i//2)):
        case Inl(yes):
            same:Eq[owned_at(combined_dict_slot(backing,capacity,mapped,present,i)),Just(Word(backing,entries_at(capacity)+dictionary_offset(i)))]=rewrite(yes,Refl())
            return sym(cong(word_block,trans(sym(same),e)))
        case Inr(no):
            none:Eq[owned_at(combined_dict_slot(backing,capacity,mapped,present,i)),Nothing[WordAddress]()]=rewrite(no,Refl())
            absent:Eq[Nothing[WordAddress](),Just(Word(b,o))]=trans(sym(none),e)
            return impossible(absent)


def combined_within(owner:Nat,backing:Nat,capacity:Nat,mapped:Bool,present:Fn[Nat,Bool],n:Nat)->Within(
        External(owner,backing),owned_addresses(trace(lambda i:combined_dict_slot(backing,capacity,mapped,present,i),0,n))):
    return footprint_within(lambda i:combined_dict_slot(backing,capacity,mapped,present,i),External(owner,backing),n,
        lambda i:lambda b:lambda o:lambda limit:lambda e:combined_member(backing,capacity,mapped,present,i,b,o,e))


def entry_word_fits(capacity:Nat,i:Nat,there:Eq[i//2<capacity,True])->Eq[
        entries_at(capacity)+dictionary_offset(i)+8<=room_of(capacity),True]:
    bound=an_entry(capacity,i//2,there)
    match look(i%2==0):
        case Inl(even):return rewrite(even,linear(bound))
        case Inr(odd):return rewrite(odd,linear(bound))


def shared_trace_empty(base:Nat)->Eq[
        trace(lambda i:dict_slot(base,True,lambda _:False,i),0,2*shared_used()),Nil[Slot]()]:
    return Refl()


def bounded_entry(capacity:Nat,n:Nat,i:Nat,fit:Eq[n<=2*capacity,True],there:Eq[i<n,True])->Eq[
        entries_at(capacity)+dictionary_offset(i)+8<=room_of(capacity),True]:
    q=division(i,2,Refl())
    rest=mod_less(i,2,Refl())
    return entry_word_fits(capacity,i,linear(fit,there,q,rest))
