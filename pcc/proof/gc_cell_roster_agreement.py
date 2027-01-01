"""Maintain exact logical object identities for known completed slab cells.

The capacity/geometry admission stays a source witness. The map is over
exact cell addresses and fresh allocation identities, not raw pointer
equality. At the completed publication/return cuts, known cell LIVE
states, heap liveness and physical object-storage liveness agree.
Private RESERVED and terminal pre-return intermediate cuts are not
classified as completed objects or completed frees.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,Data,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr,trans,sym,cong,subst
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.memory import Memory,At,Count,same_ptr,is_gone
from pcc.proof.collector_refinement import look
from pcc.proof.heap_safety import Heap,Sound,Allocate,Dispose,perform
from pcc.proof.gc_refcount_word_agreement import CountWords,flipped_false
from pcc.proof.gc_raw_terminal_heap_agreement import NoOutgoing
from pcc.proof.gc_small_cell_heap_agreement import actual_cell_birth,actual_cell_terminal
from pcc.proof.gc_cell_lifecycle_source import Cell,Live,Free,query_live
from pcc.proof.raw_birth_header_source import birth_header
from pcc.proof.managed_registry_heap import born_memory,retired_memory,physical_live,other_storage_unchanged
from pcc.proof.root_transfer import put_here,put_away


class CellTable(Data):pass


@dataclass(frozen=True)
class Cells(CellTable):
    known:Fn[Nat,Bool]
    state:Fn[Nat,Cell]
    block:Fn[Nat,Nat]


def CellAgreement(h:Heap,m:Memory,cells:CellTable)->Type:
    return Pi[Nat,lambda key:Fn[Eq[cells.known(key),True],
        And[Eq[h.live(cells.block(key)),query_live(True,cells.state(key))],
            Eq[physical_live(m,cells.block,key),query_live(True,cells.state(key))]]]]


def publish_at(cells:CellTable,key:Nat,identity:Nat)->CellTable:
    return Cells(lambda q:q==key or cells.known(q),lambda q:Live() if q==key else cells.state(q),
        lambda q:identity if q==key else cells.block(q))


def retire_at(cells:CellTable,key:Nat)->CellTable:
    return Cells(cells.known,lambda q:Free() if q==key else cells.state(q),cells.block)


def birth_other_storage(m:Memory,size:Nat,keys:Fn[Nat,Nat],q:Nat,distinct:Eq[keys(q)==m.next,False])->Eq[
        physical_live(birth_header(m,size),keys,q),physical_live(m,keys,q)]:
    apart:Eq[same_ptr(At(keys(q),0),At(m.next,0)),False]=rewrite(distinct,Refl())
    prior:Eq[born_memory(m,size).heap(keys(q))(0),m.heap(keys(q))(0)]=rewrite(distinct,Refl())
    return cong(lambda c:not is_gone(c),trans(put_away(born_memory(m,size),m.next,0,Count(nonneg(1)),keys(q),0,apart),prior))


def birth_cell_agreement(h:Heap,m:Memory,size:Nat,cells:CellTable,key:Nat,prior:CellAgreement(h,m,cells),
        distinct:Pi[Nat,lambda q:Fn[Eq[q==key,False],Fn[Eq[cells.known(q),True],Eq[cells.block(q)==m.next,False]]]],
        q:Nat,known:Eq[publish_at(cells,key,m.next).known(q),True])->And[
            Eq[perform(h,Allocate(m.next)).live(publish_at(cells,key,m.next).block(q)),query_live(True,publish_at(cells,key,m.next).state(q))],
            Eq[physical_live(birth_header(m,size),publish_at(cells,key,m.next).block,q),query_live(True,publish_at(cells,key,m.next).state(q))]]:
    match look(q==key):
        case Inl(same):
            at=nat_eq_true(q,key,same)
            proof:And[
                Eq[perform(h,Allocate(m.next)).live(publish_at(cells,key,m.next).block(key)),query_live(True,publish_at(cells,key,m.next).state(key))],
                Eq[physical_live(birth_header(m,size),publish_at(cells,key,m.next).block,key),query_live(True,publish_at(cells,key,m.next).state(key))]]=rewrite(
                    nat_eq_refl(key),rewrite(nat_eq_refl(m.next),Both(Refl(),Refl())))
            return subst(lambda v:And[
                Eq[perform(h,Allocate(m.next)).live(publish_at(cells,key,m.next).block(v)),query_live(True,publish_at(cells,key,m.next).state(v))],
                Eq[physical_live(birth_header(m,size),publish_at(cells,key,m.next).block,v),query_live(True,publish_at(cells,key,m.next).state(v))]],sym(at),proof)
        case Inr(other):
            same_known:Eq[publish_at(cells,key,m.next).known(q),cells.known(q)]=rewrite(other,Refl())
            old_known=trans(sym(same_known),known)
            apart=distinct(q)(other)(old_known)
            old=prior(q)(old_known)
            model:Eq[perform(h,Allocate(m.next)).live(cells.block(q)),h.live(cells.block(q))]=rewrite(flipped_false(cells.block(q),m.next,apart),Refl())
            return rewrite(other,Both(trans(model,old.left),trans(birth_other_storage(m,size,cells.block,q,apart),old.right)))


def terminal_cell_agreement(h:Heap,m:Memory,cells:CellTable,key:Nat,prior:CellAgreement(h,m,cells),
        distinct:Pi[Nat,lambda q:Fn[Eq[q==key,False],Fn[Eq[cells.known(q),True],Eq[cells.block(q)==cells.block(key),False]]]],
        q:Nat,known:Eq[retire_at(cells,key).known(q),True])->And[
            Eq[perform(h,Dispose(cells.block(key))).live(retire_at(cells,key).block(q)),query_live(True,retire_at(cells,key).state(q))],
            Eq[physical_live(retired_memory(m,cells.block(key)),retire_at(cells,key).block,q),query_live(True,retire_at(cells,key).state(q))]]:
    match look(q==key):
        case Inl(same):
            at=nat_eq_true(q,key,same)
            proof:And[
                Eq[perform(h,Dispose(cells.block(key))).live(cells.block(key)),query_live(True,retire_at(cells,key).state(key))],
                Eq[physical_live(retired_memory(m,cells.block(key)),cells.block,key),query_live(True,retire_at(cells,key).state(key))]]=rewrite(
                    nat_eq_refl(key),rewrite(nat_eq_refl(cells.block(key)),Both(Refl(),Refl())))
            return subst(lambda v:And[
                Eq[perform(h,Dispose(cells.block(key))).live(retire_at(cells,key).block(v)),query_live(True,retire_at(cells,key).state(v))],
                Eq[physical_live(retired_memory(m,cells.block(key)),retire_at(cells,key).block,v),query_live(True,retire_at(cells,key).state(v))]],sym(at),proof)
        case Inr(other):
            apart=distinct(q)(other)(known)
            before=prior(q)(known)
            model:Eq[perform(h,Dispose(cells.block(key))).live(cells.block(q)),h.live(cells.block(q))]=rewrite(
                flipped_false(cells.block(q),cells.block(key),apart),Refl())
            return rewrite(other,Both(trans(model,before.left),
                trans(other_storage_unchanged(m,cells.block(key),cells.block,q,apart),before.right)))


def actual_birth_roster(h:Heap,m:Memory,size:Nat,cells:CellTable,key:Nat,
        prior:CellAgreement(h,m,cells),good:Sound[h],words:CountWords(h,m),fresh:Eq[h.live(m.next),False],
        valid:Eq[16<=size,True],private:Fn[Eq[cells.known(key),True],Eq[query_live(True,cells.state(key)),False]],
        distinct:Pi[Nat,lambda q:Fn[Eq[q==key,False],Fn[Eq[cells.known(q),True],Eq[cells.block(q)==m.next,False]]]])->And[
            Sound[perform(h,Allocate(m.next))],
            And[CountWords(perform(h,Allocate(m.next)),birth_header(m,size)),
                CellAgreement(perform(h,Allocate(m.next)),birth_header(m,size),publish_at(cells,key,m.next))]]:
    identity:Eq[publish_at(cells,key,m.next).block(key),m.next]=rewrite(nat_eq_refl(key),Refl())
    result=actual_cell_birth(h,m,size,good,words,fresh,valid,publish_at(cells,key,m.next).block,key,identity)
    return Both(result.right.right.left,Both(result.right.right.right,
        lambda q:lambda known:birth_cell_agreement(h,m,size,cells,key,prior,distinct,q,known)))


def actual_terminal_roster(h:Heap,m:Memory,cells:CellTable,key:Nat,prior:CellAgreement(h,m,cells),
        good:Sound[h],words:CountWords(h,m),known:Eq[cells.known(key),True],live:Eq[cells.state(key),Live()],
        zero:Eq[h.counts(cells.block(key)),0],unrooted:Eq[h.rooted(cells.block(key)),False],none:NoOutgoing(h.edges,cells.block(key)),
        distinct:Pi[Nat,lambda q:Fn[Eq[q==key,False],Fn[Eq[cells.known(q),True],Eq[cells.block(q)==cells.block(key),False]]]])->And[
            Sound[perform(h,Dispose(cells.block(key)))],
            And[CountWords(perform(h,Dispose(cells.block(key))),retired_memory(m,cells.block(key))),
                CellAgreement(perform(h,Dispose(cells.block(key))),retired_memory(m,cells.block(key)),retire_at(cells,key))]]:
    result=actual_cell_terminal(h,m,cells.block(key),good,words,zero,unrooted,none,cells.block,key,Refl())
    return Both(result.right.right.right.left,Both(result.right.right.right.right.left,
        lambda q:lambda still:terminal_cell_agreement(h,m,cells,key,prior,distinct,q,still)))
