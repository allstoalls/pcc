"""Connect the source-modeled deallocator with a completed slab-cell return.

The actual successful slot visit changes no allocation residency. The
selected exact cell then has the LIVE -> FREE source transition and loses
its logical block, while all distinct known cells retain their physical
identity. Raw registry keys must be separate from this slab allocation.
The returned CellTable is a physical roster; its global abstract heap
agreement and allocator lifetime/geometry admission are separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr,Unit,Tt,trans,sym,cong,subst
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.memory import World,Memory,Out,At,Done,Count,dispose,free,bind
from pcc.proof.collector_yard import Yard,Standing,Slotted,joins,end_all
from pcc.proof.collector_free import frees_block
from pcc.proof.collector_refinement import look
from pcc.proof.gc_disposal_slot_registry_frame import storage_words
from pcc.proof.gc_cell_roster_agreement import CellTable,retire_at
from pcc.proof.gc_cell_lifecycle_source import Live,Free,Result,retire_live,query_live
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,HeaderFrame,ResidentFrame,Next,Stop
from pcc.proof.managed_registry_heap import physical_live,retired_memory,retired_storage_gone,other_storage_unchanged


def PhysicalCells(m:Memory,cells:CellTable)->Type:
    return Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],
        Eq[physical_live(m,cells.block,q),query_live(True,cells.state(q))]]]


def returned_cell(y:Yard,off:Fn[Nat,Bool],before_counts:Fn[Nat,Nat],after_counts:Fn[Nat,Nat],
        m:Memory,cells:CellTable,key:Nat,out:Out[Unit],
        prior:Standing[y,off,joins(off,cells.block(key)),before_counts,m],
        zero:Eq[m.heap(cells.block(key))(0),Count(nonneg(0))],
        slotted:Slotted[y,off,cells.block(key),after_counts,m,out],old:PhysicalCells(m,cells),
        distinct:Pi[Nat,lambda q:Fn[Eq[q==key,False],Fn[Eq[cells.known(q),True],Eq[cells.block(q)==cells.block(key),False]]]],
        q:Nat,known:Eq[retire_at(cells,key).known(q),True])->Eq[
            physical_live(retired_memory(slotted.after,cells.block(key)),retire_at(cells,key).block,q),
            query_live(True,retire_at(cells,key).state(q))]:
    match look(q==key):
        case Inl(same):
            at=nat_eq_true(q,key,same)
            here:Eq[physical_live(retired_memory(slotted.after,cells.block(key)),cells.block,key),
                query_live(True,retire_at(cells,key).state(key))]=rewrite(nat_eq_refl(key),
                    retired_storage_gone(slotted.after,cells.block(key),cells.block,key,Refl()))
            return subst(lambda v:Eq[physical_live(retired_memory(slotted.after,cells.block(key)),retire_at(cells,key).block,v),
                query_live(True,retire_at(cells,key).state(v))],sym(at),here)
        case Inr(other):
            apart=distinct(q)(other)(known)
            return rewrite(other,trans(other_storage_unchanged(slotted.after,cells.block(key),cells.block,q,apart),
                trans(storage_words(y,off,cells.block(key),before_counts,after_counts,m,out,prior,zero,slotted,cells.block,q),old(q)(known))))


def actual_cell_dispose(w:World,y:Yard,off:Fn[Nat,Bool],before_counts:Fn[Nat,Nat],after_counts:Fn[Nat,Nat],
        r:Registry,cells:CellTable,key:Nat,live:Eq[cells.state(key),Live()],known:Eq[cells.known(key),True],
        prior:Standing[y,off,joins(off,cells.block(key)),before_counts,r.memory],
        zero:Eq[r.memory.heap(cells.block(key))(0),Count(nonneg(0))],
        slotted:Slotted[y,off,cells.block(key),after_counts,r.memory,end_all(r.memory,w.slots_of(At(cells.block(key),0)))],
        old:PhysicalCells(r.memory,cells),
        distinct:Pi[Nat,lambda q:Fn[Eq[q==key,False],Fn[Eq[cells.known(q),True],Eq[cells.block(q)==cells.block(key),False]]]],
        raw_apart:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[r.block_of(r.read(q))==cells.block(key),False]]])->And[
            Eq[dispose(w,r.memory,At(cells.block(key),0)),Done(retired_memory(slotted.after,cells.block(key)),Tt())],
            And[Eq[retire_live(cells.state(key)),Result(True,Free())],
                And[PhysicalCells(retired_memory(slotted.after,cells.block(key)),retire_at(cells,key)),
                    RegistryHistory[r,Image(retired_memory(slotted.after,cells.block(key)),r.block_of,r.read)]]]]:
    u=cells.block(key)
    out=end_all(r.memory,w.slots_of(At(u,0)))
    prefix:Eq[dispose(w,r.memory,At(u,0)),free(slotted.after,At(u,0))]=cong(
        lambda result:bind(result,lambda m:lambda _:free(m,At(u,0))),slotted.ended)
    ending=trans(prefix,frees_block(slotted.after,u,slotted.zero))
    frame=HeaderFrame(slotted.after)
    freed=ResidentFrame(retired_memory(slotted.after,u))
    registry:RegistryHistory[r,Image(retired_memory(slotted.after,u),r.block_of,r.read)]=Next(frame,
        lambda k:storage_words(y,off,u,before_counts,after_counts,r.memory,out,prior,zero,slotted,r.block_of,k),
        Next(freed,lambda q:lambda nz:other_storage_unchanged(slotted.after,u,r.block_of,r.read(q),raw_apart(q)(nz)),Stop()))
    return Both(ending,Both(rewrite(live,Refl()),Both(
        lambda q:lambda seen:returned_cell(y,off,before_counts,after_counts,r.memory,cells,key,out,prior,zero,slotted,old,distinct,q,seen),
        registry)))
