"""Actual selected survivor writes derive the ordered physical Named array.

A row is the actual current node owner, not an independent pointer. Each
write at the next index consumes exactly one selected survivor identity;
non-write source actions preserve the written prefix with explicit actual
frames. The finite history derives the final array words and exact ending
index instead of a supplied post-cut bag frame. Admission of all actual
free-loop branch/node/marker steps and actual allocation identity is still
separate; the previous exact allocation theorem provides raw capacity.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Pi,Data,nonneg,suc,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,Unit,Tt,trans,cong,sym
from pcc.proof.memory import Memory,At,Link,Done,Out,put,bind,same_ptr,store
from pcc.proof.collector_refinement import reads_ptr,step,and_left_false
from pcc.proof.arithmetic import nat_eq_refl,zero_add
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.collector_worklist import usable
from pcc.proof.collector_free import stores_link,Named,NamedEnd,NamedNext,Under,below_not
from pcc.proof.collector_finish import size_of
from pcc.proof.gc_survivor_array_store_source import store_survivor_node


def written_row(m:Memory,bag:Nat,index:Nat,u:Nat)->Memory:return put(m,At(bag,0),index*8,Link(At(u,0)))


def actual_survivor_store(m:Memory,bag:Nat,index:Nat,node:Nat,u:Nat,owner:Eq[m.heap(node)(0),Link(At(u,0))],room:Eq[usable(m.heap(bag)(index*8)),True])->Eq[
        store_survivor_node(m,bag,index,node),Done(written_row(m,bag,index,u),Tt())]:
    written:Eq[store(m,At(bag,0),index*8,Link(At(u,0))),Done(written_row(m,bag,index,u),Tt())]=rewrite(zero_add(index*8),stores_link(m,bag,index*8,u,room))
    return step(reads_ptr(m,At(node,0),0,At(u,0),owner),written)


class BagWrites[bag:Nat,i:Nat,rows:List[Nat],m:Memory,end_i:Nat,end:Memory](Data):pass


@dataclass(frozen=True)
class BagDone[bag:Nat,i:Nat,m:Memory](BagWrites[bag,i,Nil(),m,i,m]):pass


@dataclass(frozen=True)
class BagFrame[bag:Nat,i:Nat,rows:List[Nat],m:Memory,end_i:Nat,end:Memory](BagWrites[bag,i,rows,m,end_i,end]):
    after:Memory
    action:Fn[Memory,Out[Unit]]
    observed:Eq[action(m),Done(after,Tt())]
    prefix:Under(bag,0,i,m,after)
    tail:BagWrites[bag,i,rows,after,end_i,end]


@dataclass(frozen=True)
class BagStore[bag:Nat,i:Nat,u:Nat,rows:List[Nat],m:Memory,end_i:Nat,end:Memory](BagWrites[bag,i,Cons(u,rows),m,end_i,end]):
    node:Nat
    owner:Eq[m.heap(node)(0),Link(At(u,0))]
    room:Eq[usable(m.heap(bag)(i*8)),True]
    tail:BagWrites[bag,suc(i),rows,written_row(m,bag,i,u),end_i,end]


def bag_operation(bag:Nat,i:Nat,rows:List[Nat],m:Memory,end_i:Nat,end:Memory,h:BagWrites[bag,i,rows,m,end_i,end])->Fn[Memory,Out[Unit]]:
    match rows,h:
        case Nil(),BagDone():return lambda image:Done(image,Tt())
        case _,BagFrame(after,action,_,_,tail):return lambda image:bind(action(image),lambda next:lambda _:
            bag_operation(bag,i,rows,after,end_i,end,tail)(next))
        case Cons(u,rest),BagStore(node,_,_,tail):return lambda image:bind(store_survivor_node(image,bag,i,node),lambda next:lambda _:
            bag_operation(bag,suc(i),rest,written_row(m,bag,i,u),end_i,end,tail)(next))


def bag_run(bag:Nat,i:Nat,rows:List[Nat],m:Memory,end_i:Nat,end:Memory,h:BagWrites[bag,i,rows,m,end_i,end])->Eq[
        bag_operation(bag,i,rows,m,end_i,end,h)(m),Done(end,Tt())]:
    match rows,h:
        case Nil(),BagDone():return Refl()
        case _,BagFrame(after,action,observed,prefix,tail):
            return step(observed,bag_run(bag,i,rows,after,end_i,end,tail))
        case Cons(u,rest),BagStore(node,owner,room,tail):
            return step(actual_survivor_store(m,bag,i,node,u,owner,room),bag_run(bag,suc(i),rest,written_row(m,bag,i,u),end_i,end,tail))


def previous_row_frame(m:Memory,bag:Nat,i:Nat,u:Nat,j:Nat,earlier:Eq[j<i,True])->Eq[written_row(m,bag,i,u).heap(bag)(j*8),m.heap(bag)(j*8)]:
    different:Eq[j*8==i*8,False]=below_not(j*8,i*8,linear(earlier))
    apart:Eq[same_ptr(At(bag,j*8),At(bag,i*8)),False]=and_left_false(j*8==i*8,bag==bag,different)
    return rewrite(zero_add(i*8),put_away(m,bag,i*8,Link(At(u,0)),bag,j*8,apart))


def bag_under_at(bag:Nat,i:Nat,rows:List[Nat],m:Memory,end_i:Nat,end:Memory,h:BagWrites[bag,i,rows,m,end_i,end],j:Nat,
        earlier:Eq[j<i,True])->Eq[end.heap(bag)(j*8),m.heap(bag)(j*8)]:
    match rows,h:
        case Nil(),BagDone():return Refl()
        case _,BagFrame(after,_,_,prefix,tail):return trans(bag_under_at(bag,i,rows,after,end_i,end,tail,j,earlier),trans(cong(lambda o:after.heap(bag)(o),sym(zero_add(j*8))),trans(prefix(j)(earlier),cong(lambda o:m.heap(bag)(o),zero_add(j*8)))))
        case Cons(u,rest),BagStore(_,_,_,tail):return trans(bag_under_at(bag,suc(i),rest,written_row(m,bag,i,u),end_i,end,tail,j,linear(earlier)),
            previous_row_frame(m,bag,i,u,j,earlier))


def bag_named(bag:Nat,i:Nat,rows:List[Nat],m:Memory,end_i:Nat,end:Memory,h:BagWrites[bag,i,rows,m,end_i,end])->Named[end,bag,0,i,rows]:
    match rows,h:
        case Nil(),BagDone():return NamedEnd()
        case _,BagFrame(after,_,_,_,tail):return bag_named(bag,i,rows,after,end_i,end,tail)
        case Cons(u,rest),BagStore(_,_,_,tail):
            after=written_row(m,bag,i,u)
            preserved=bag_under_at(bag,suc(i),rest,after,end_i,end,tail,i,linear())
            stored:Eq[after.heap(bag)(i*8),Link(At(u,0))]=rewrite(zero_add(i*8),put_here(m,bag,i*8,Link(At(u,0))))
            exact=trans(preserved,stored)
            return NamedNext(trans(cong(lambda o:end.heap(bag)(o),zero_add(i*8)),exact),bag_named(bag,suc(i),rest,after,end_i,end,tail))


def bag_count(bag:Nat,i:Nat,rows:List[Nat],m:Memory,end_i:Nat,end:Memory,h:BagWrites[bag,i,rows,m,end_i,end])->Eq[end_i,i+size_of(rows)]:
    match rows,h:
        case Nil(),BagDone():return linear()
        case _,BagFrame(after,_,_,_,tail):return bag_count(bag,i,rows,after,end_i,end,tail)
        case Cons(u,rest),BagStore(_,_,_,tail):return linear(bag_count(bag,suc(i),rest,written_row(m,bag,i,u),end_i,end,tail))
