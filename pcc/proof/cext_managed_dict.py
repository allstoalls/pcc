"""Proof of the admitted fixed-size managed-dictionary owning slot.

For the new, aligned tail slot the offset cannot overlap the C struct
or run past the signed size limit. Every successful managed visit/clear
names the same guarded field and a Python subtype skips its duplicate
dictionary slot. At clearing, the graph edge transfers to a displaced
owner before the header decrement; a second serialized clear sees null.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr,trans
from pcc.proof.memory import Memory,At,Null,Link,same_ptr
from pcc.proof.collection import Ref,Member
from pcc.proof.collector_refinement import look,and_left_false
from pcc.proof.heap_safety import Heap,Sound,Take,Release,perform,Run,Then,Stop,run_good
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_mutator_field_moves import field_remove
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.cext_managed_dict_source import rounded,dict_slot,managed_slot,subtype_slot,should_visit,cleared_word


def rounded_bounds(q:Nat,r:Nat,small:Eq[r<8,True])->And[
        Eq[8*q+r<=rounded(q,r),True],Eq[rounded(q,r)<=8*q+r+7,True]]:
    match look(r==0):
        case Inl(zero):return rewrite(zero,Both(linear(zero),linear(zero)))
        case Inr(nonzero):return rewrite(nonzero,Both(linear(small),linear(nonzero)))


def ready_extent(q:Nat,r:Nat,small:Eq[r<8,True],
        minimum:Eq[24<=8*q+r,True],bounded:Eq[8*q+r<=9223372036854775792,True])->And[
        Eq[24<=rounded(q,r),True],Eq[rounded(q,r)+8<=9223372036854775807,True]]:
    bounds=rounded_bounds(q,r,small)
    return Both(linear(minimum,bounds.left),linear(bounded,bounds.right))


def admitted_slot(owner:Nat,offset:Nat,extent:Nat,positive:Eq[0<offset,True],within:Eq[offset+8<=extent,True])->And[
        Eq[dict_slot(owner,offset,extent,True),At(owner,offset)],
        And[Eq[managed_slot(owner,offset,extent,True,True),At(owner,offset)],
            Eq[subtype_slot(owner,offset,True),Null()]]]:
    return rewrite(positive,rewrite(within,Both(Refl(),Both(Refl(),Refl()))))


def no_second_clear(m:Memory,owner:Nat,offset:Nat)->And[Eq[cleared_word(m,owner,offset).heap(owner)(offset),Link(Null())],
        Eq[should_visit(True,False),False]]:
    return Both(put_here(m,owner,offset,Link(Null())),Refl())


def header_apart(owner:Nat,offset:Nat,positive:Eq[0<offset,True],q:Nat)->Eq[same_ptr(At(q,0),At(owner,offset)),False]:
    match offset:
        case 0:return impossible(positive)
        case _:return Refl()


def clear_managed_edge(h:Heap,m:Memory,owner:Nat,offset:Nat,v:Nat,positive:Eq[0<offset,True],
        old:Eq[m.heap(owner)(offset),Link(At(v,0))],edge:Member[Ref(owner,v),h.edges],
        good:Sound[h],words:CountWords(h,m))->And[
        Eq[cleared_word(m,owner,offset).heap(owner)(offset),Link(Null())],
        And[Sound[perform(h,Take(owner,v))],And[CountWords(perform(h,Take(owner,v)),cleared_word(m,owner,offset)),
        Run[h,perform(perform(h,Take(owner,v)),Release(v))]]]]:
    run:Run[h,perform(h,Take(owner,v))]=Then(Take(owner,v),edge,Stop())
    kept:CountWords(perform(h,Take(owner,v)),cleared_word(m,owner,offset))=lambda q:lambda live:trans(
        put_away(m,owner,offset,Link(Null()),q,0,header_apart(owner,offset,positive,q)),words(q)(live))
    return Both(put_here(m,owner,offset,Link(Null())),
        Both(run_good(h,perform(h,Take(owner,v)),run,good),Both(kept,field_remove(h,owner,v,edge))))
