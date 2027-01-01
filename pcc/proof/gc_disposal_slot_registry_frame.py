"""Actual successful deallocator slot visits preserve registry residency.

The Slotted proof already identifies every source end-slot operation:
owned slots are clear, base slots lose counts, and no object storage
ends before free. Its standing count/zero, ended and non-object word
frames imply physical storage-liveness equality for every registry key.
This closes the header-frame cut before an admitted raw removal;
actual terminal callbacks and ancillary payload release remain separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr,trans,sym,cong,And,Both,Tt,Unit
from pcc.proof.memory import Memory,World,At,Out,Done,Count,is_gone,dispose,bind,free
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import look,both_false,step
from pcc.proof.collector_yard import Yard,Standing,Slotted,joins,end_all
from pcc.proof.collector_free import frees_block
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory,Next,Stop,HeaderFrame,RemoveRelease,ReleaseInput,released


def storage_words(y:Yard,off:Fn[Nat,Bool],u:Nat,before_counts:Fn[Nat,Nat],after_counts:Fn[Nat,Nat],
        m:Memory,out:Out[Unit],prior:Standing[y,off,joins(off,u),before_counts,m],
        zero:Eq[m.heap(u)(0),Count(nonneg(0))],slotted:Slotted[y,off,u,after_counts,m,out],
        keys:Fn[Nat,Nat],key:Nat)->Eq[physical_live(slotted.after,keys,key),physical_live(m,keys,key)]:
    b=keys(key)
    match look(y.s.thing(b)):
        case Inr(no):
            return cong(lambda c:not is_gone(c),slotted.aside(b)(0)(no))
        case Inl(thing):
            match look(off(b)):
                case Inl(dead):
                    return cong(lambda c:not is_gone(c),trans(slotted.standing.ended(b)(0)(dead),sym(prior.ended(b)(0)(dead))))
                case Inr(live):
                    match look(b==u):
                        case Inl(same):
                            match nat_eq_true(b,u,same):
                                case Refl():
                                    return cong(lambda c:not is_gone(c),trans(slotted.zero,sym(zero)))
                        case Inr(other):
                            quiet:Eq[joins(off,u)(b),False]=both_false(off(b),b==u,live,other)
                            new=slotted.standing.counted(b)(thing)(quiet)
                            old=prior.counted(b)(thing)(quiet)
                            return trans(cong(lambda c:not is_gone(c),new),sym(cong(lambda c:not is_gone(c),old)))


def actual_raw_dispose(w:World,y:Yard,off:Fn[Nat,Bool],u:Nat,before_counts:Fn[Nat,Nat],after_counts:Fn[Nat,Nat],
        r:Registry,prior:Standing[y,off,joins(off,u),before_counts,r.memory],zero:Eq[r.memory.heap(u)(0),Count(nonneg(0))],
        slotted:Slotted[y,off,u,after_counts,r.memory,end_all(r.memory,w.slots_of(At(u,0)))],
        bits:Nat,origin:Nat,home:Fn[Nat,Nat],
        cut:ReleaseInput[Image(slotted.after,r.block_of,r.read),u,bits,origin,home])->And[
        Eq[dispose(w,r.memory,At(u,0)),Done(released(Image(slotted.after,r.block_of,r.read),u,bits,origin,home).memory,Tt())],
        RegistryHistory[r,released(Image(slotted.after,r.block_of,r.read),u,bits,origin,home)]]:
    prefix:Eq[dispose(w,r.memory,At(u,0)),free(slotted.after,At(u,0))]=cong(
        lambda out:bind(out,lambda m:lambda _:free(m,At(u,0))),slotted.ended)
    ending=trans(prefix,frees_block(slotted.after,u,slotted.zero))
    registry=Next(HeaderFrame(slotted.after),lambda key:storage_words(y,off,u,before_counts,after_counts,r.memory,
        end_all(r.memory,w.slots_of(At(u,0))),prior,zero,slotted,r.block_of,key),
        Next(RemoveRelease(u,bits,origin,home),cut,Stop()))
    return Both(ending,registry)
