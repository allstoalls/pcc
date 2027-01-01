"""Owned slot geometry for the remaining inline visitor families.

The current source ordinal loops for functions, iterators, generators,
coroutines, tasks, virtual threads, exceptions, properties, wrapper
objects, FILE and Thread are all owner-inline. Distinct offsets follow
from monotone rank formulae (positive stride plus ordered gaps).
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,Maybe,Just,And,Both,Inl,Inr,Empty,cong,sym,trans
from pcc.proof.memory import At,Field,Slot
from pcc.proof.runtime import nonneg
from pcc.proof.collector_refinement import look
from pcc.proof.core_slot_slices_source import trace
from pcc.proof.gc_slot_ordinal_freshness import owned_at,distinct_actual_trace
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,owned_addresses,AddressesOnce
from pcc.proof.gc_core_owned_addresses import offset_of
from pcc.proof.gc_owned_trace_footprint import footprint_within,word_block
from pcc.proof.gc_list_storage_identity import Inline
from pcc.proof.gc_single_backing_global_freshness import Within


from pcc.proof.gc_remaining_inline_arithmetic import Family,Function,Iterator,Generator,Coroutine,Task,VThread,ExceptionObject,Property,Single,File,Thread,total,source_offset,ranked,rank_strict,source_rank


def slot(f:Family,owner:Nat,i:Nat)->Maybe[Slot]:
    return Just(Field(At(owner,source_offset(f,i)),nonneg(1)))


def unequal(f:Family,owner:Nat,i:Nat,j:Nat,b:Nat,o:Nat,less:Eq[i<j,True],bound:Eq[j<total(f),True],
        a:Eq[owned_at(slot(f,owner,i)),Just(Word(b,o))],c:Eq[owned_at(slot(f,owner,j)),Just(Word(b,o))])->Empty:
    bound_i:Eq[i<total(f),True]=linear(less,bound)
    return linear(rank_strict(f,i,j,less),source_rank(f,i,bound_i),source_rank(f,j,bound),cong(offset_of,a),cong(offset_of,c))


def remaining_footprint(f:Family,owner:Nat)->And[
        AddressesOnce(owned_addresses(trace(lambda i:slot(f,owner,i),0,total(f)))),
        Within(Inline(owner),owned_addresses(trace(lambda i:slot(f,owner,i),0,total(f))))]:
    return Both(distinct_actual_trace(lambda i:slot(f,owner,i),total(f),0,total(f),linear(),
        lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:unequal(f,owner,i,j,b,o,less,bound,a,c)),
        footprint_within(lambda i:slot(f,owner,i),Inline(owner),total(f),
            lambda i:lambda b:lambda o:lambda bound:lambda e:sym(cong(word_block,e))))
