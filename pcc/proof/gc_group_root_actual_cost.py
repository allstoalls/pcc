"""Memory operation count of the actual path-halving grouping loop.

A completed walk is admitted by the same load/store values and memory
images as the mechanically translated collector_groups_source. A loop
iteration performs two parent reads and one parent write; the initial
root call performs one more parent read. The bound is on physical word
operations, not milliseconds, and is conditional on finite successful
walks. Parent paths and successful termination are supplied by the
collector's existing Rooted/Linked proofs.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data,suc,linear
from pcc.proof.prelude import Eq,Refl,And,Both,Tt,cong
from pcc.proof.memory import Memory,World,Ptr,Out,Done,Link,load_ptr,store,same_ptr
from pcc.proof.collector_groups_source import group_root_loop1,group_root
from pcc.proof.collector_groups import if_not,if_so
from pcc.proof.collector_refinement import step


class Walk[w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr,end:Memory,root:Ptr](Data):pass


@dataclass(frozen=True)
class AtRoot[w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr](Walk[w,suc(fuel),m,node,parent,m,node]):
    same:Eq[same_ptr(parent,node),True]


@dataclass(frozen=True)
class Halve[w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr,end:Memory,root:Ptr](Walk[w,suc(fuel),m,node,parent,end,root]):
    above:Ptr
    changed:Memory
    following:Ptr
    different:Eq[same_ptr(parent,node),False]
    read_above:Eq[load_ptr(m,parent,8),Done(m,above)]
    write_parent:Eq[store(m,node,8,Link(above)),Done(changed,Tt())]
    read_following:Eq[load_ptr(changed,above,8),Done(changed,following)]
    rest:Walk[w,fuel,changed,above,following,end,root]


def follows_source(w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr,end:Memory,root:Ptr,
        walk:Walk[w,fuel,m,node,parent,end,root])->Eq[group_root_loop1(fuel,w,m,node,parent),Done(end,root)]:
    match walk:
        case AtRoot(same):return if_not(same,Refl())
        case Halve(above,changed,following,different,read_above,write_parent,read_following,rest):
            return if_so(different,step(read_above,step(write_parent,step(read_following,
                follows_source(w,fuel-1,changed,above,following,end,root,rest)))))


def iterations(w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr,end:Memory,root:Ptr,
        walk:Walk[w,fuel,m,node,parent,end,root])->Nat:
    match walk:
        case AtRoot(_):return 0
        case Halve(above,changed,following,_,_,_,_,rest):return 1+iterations(w,fuel-1,changed,above,following,end,root,rest)


def fuel_bound(w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr,end:Memory,root:Ptr,
        walk:Walk[w,fuel,m,node,parent,end,root])->Eq[iterations(w,fuel,m,node,parent,end,root,walk)+1<=fuel,True]:
    match walk:
        case AtRoot(_):return linear()
        case Halve(above,changed,following,_,_,_,_,rest):return linear(fuel_bound(w,fuel-1,changed,above,following,end,root,rest))


def reads(w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr,end:Memory,root:Ptr,
        walk:Walk[w,fuel,m,node,parent,end,root])->Nat:
    match walk:
        case AtRoot(_):return 0
        case Halve(above,changed,following,_,_,_,_,rest):return 2+reads(w,fuel-1,changed,above,following,end,root,rest)


def writes(w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr,end:Memory,root:Ptr,
        walk:Walk[w,fuel,m,node,parent,end,root])->Nat:
    match walk:
        case AtRoot(_):return 0
        case Halve(above,changed,following,_,_,_,_,rest):return 1+writes(w,fuel-1,changed,above,following,end,root,rest)


def exact_reads(w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr,end:Memory,root:Ptr,
        walk:Walk[w,fuel,m,node,parent,end,root])->Eq[reads(w,fuel,m,node,parent,end,root,walk),2*iterations(w,fuel,m,node,parent,end,root,walk)]:
    match walk:
        case AtRoot(_):return Refl()
        case Halve(above,changed,following,_,_,_,_,rest):return linear(exact_reads(w,fuel-1,changed,above,following,end,root,rest))


def exact_writes(w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr,end:Memory,root:Ptr,
        walk:Walk[w,fuel,m,node,parent,end,root])->Eq[writes(w,fuel,m,node,parent,end,root,walk),iterations(w,fuel,m,node,parent,end,root,walk)]:
    match walk:
        case AtRoot(_):return Refl()
        case Halve(above,changed,following,_,_,_,_,rest):return linear(exact_writes(w,fuel-1,changed,above,following,end,root,rest))


def actual_root_cost(w:World,fuel:Nat,m:Memory,node:Ptr,parent:Ptr,end:Memory,root:Ptr,
        initial:Eq[load_ptr(m,node,8),Done(m,parent)],walk:Walk[w,fuel,m,node,parent,end,root])->And[
            Eq[group_root(fuel,w,m,node),Done(end,root)],
            Eq[1+reads(w,fuel,m,node,parent,end,root,walk)+writes(w,fuel,m,node,parent,end,root,walk)<=3*fuel,True]]:
    return Both(step(initial,step(follows_source(w,fuel,m,node,parent,end,root,walk),Refl())),
        linear(fuel_bound(w,fuel,m,node,parent,end,root,walk),exact_reads(w,fuel,m,node,parent,end,root,walk),exact_writes(w,fuel,m,node,parent,end,root,walk)))
