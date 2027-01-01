"""The physical counted release loop preserves storage until terminal work.

Both the old and new Owed witnesses name the same base memory. For a
remaining object, both headers are counts (including zero); for any
other allocation, the corresponding non-owner word is unchanged.
Thus an actual combined release has a derived raw-registry HeaderFrame,
not an independent assertion that all objects remain allocated after
arbitrary deallocator/callback work. Such terminal work is a later cut.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Bool,nonneg
from pcc.proof.prelude import Eq,Refl,Inl,Inr,And,Both,trans,sym,cong,Unit,Tt
from pcc.proof.memory import Memory,Out,Count,is_gone
from pcc.proof.collector_refinement import look,and_left_false
from pcc.proof.collector_finish import Owed,Let
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,Next,Stop,HeaderFrame


def release_storage(thing:Fn[Nat,Bool],base:Memory,before_counts:Fn[Nat,Nat],after_counts:Fn[Nat,Nat],
        before:Memory,after:Memory,old:Owed[thing,base,before_counts,before],new:Owed[thing,base,after_counts,after],
        keys:Fn[Nat,Nat],key:Nat)->Eq[physical_live(after,keys,key),physical_live(before,keys,key)]:
    v=keys(key)
    match look(thing(v)):
        case Inl(live):
            return trans(cong(lambda c:not is_gone(c),new.counted(v)(live)),
                sym(cong(lambda c:not is_gone(c),old.counted(v)(live))))
        case Inr(other):
            same=and_left_false(thing(v),True,other)
            return cong(lambda c:not is_gone(c),trans(new.same(v)(0)(same),sym(old.same(v)(0)(same))))


def actual_release_history(thing:Fn[Nat,Bool],base:Memory,before_counts:Fn[Nat,Nat],after_counts:Fn[Nat,Nat],
        r:Registry,old:Owed[thing,base,before_counts,r.memory],out:Out[Unit],
        actual:Let[thing,base,after_counts,out])->RegistryHistory[r,Image(actual.after,r.block_of,r.read)]:
    return Next(HeaderFrame(actual.after),
        lambda key:release_storage(thing,base,before_counts,after_counts,r.memory,actual.after,old,actual.owed,r.block_of,key),
        Stop())
