"""Construct the continuation root Frames witness, including linked cache holes."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,Int,Fn,nonneg
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Or
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Count,Flags
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_roots import Frames,Framed,NoFrame,Unmapped,MapOf,Slots,many
from pcc.proof.collector_runtime import Rooted,Rooting,Roots,Listed
from pcc.proof.collector_frames import StackFrames
from pcc.proof.collector_root_model import Handles
from pcc.proof.collector_worklist import Setting


class Continuations[k:Layout,m:Memory,p:Ptr,groups:List[List[Maybe[Nat]]]](Data):pass
@dataclass(frozen=True)
class NoneLinked[k:Layout,m:Memory](Continuations[k,m,Null(),Nil()]):pass

@dataclass(frozen=True)
class DormantNode[k:Layout,m:Memory,b:Nat,rest:List[List[Maybe[Nat]]]](
        Continuations[k,m,At(b,0),Cons(Nil(),rest)]):
    following:Ptr
    outside:Eq[k.is_node(b),False]
    has_map:Eq[m.heap(b)(0),Link(Null())]
    has_slots:Eq[m.heap(b)(8),Link(Null())]
    has_next:Eq[m.heap(b)(16),Link(following)]
    count:Eq[m.heap(b)(24),Count(nonneg(0))]
    more:Continuations[k,m,following,rest]

@dataclass(frozen=True)
class ActiveNode[k:Layout,m:Memory,b:Nat,items:List[Maybe[Nat]],rest:List[List[Maybe[Nat]]]](
        Continuations[k,m,At(b,0),Cons(items,rest)]):
    map_block:Nat
    map_offset:Nat
    slots_block:Nat
    slots_offset:Nat
    following:Ptr
    z:Int
    outside:Eq[k.is_node(b),False]
    has_map:Eq[m.heap(b)(0),Link(At(map_block,map_offset))]
    has_slots:Eq[m.heap(b)(8),Link(At(slots_block,slots_offset))]
    has_next:Eq[m.heap(b)(16),Link(following)]
    count:Eq[m.heap(b)(24),Count(nonneg(many(items)))]
    map_outside:Eq[k.is_node(map_block),False]
    map_word:Eq[m.heap(map_block)(map_offset),Count(z)]
    signed:Or[Eq[z,nonneg(many(items))],Eq[z,nonneg(0)-nonneg(many(items))]]
    few:Eq[many(items)<=100000,True]
    slots:Slots[k,m,slots_block,slots_offset,0,items]
    more:Continuations[k,m,following,rest]


def continuation_frames(k:Layout,m:Memory,p:Ptr,groups:List[List[Maybe[Nat]]],
        observed:Continuations[k,m,p,groups])->Frames[k,m,p,groups]:
    match p,groups,observed:
        case Null(),Nil(),NoneLinked():return NoFrame()
        case At(b,0),Cons(Nil(),rest),DormantNode(following,outside,has_map,has_slots,has_next,count,more):
            return Framed(Null(),Null(),following,outside,has_map,has_slots,has_next,Unmapped(),
                continuation_frames(k,m,following,rest,more))
        case At(b,0),Cons(items,rest),ActiveNode(c,p0,s,o,following,z,outside,has_map,has_slots,has_next,count,map_outside,map_word,signed,few,slots,more):
            return Framed(At(c,p0),At(s,o),following,outside,has_map,has_slots,has_next,
                MapOf(z,map_outside,map_word,signed,few,slots),continuation_frames(k,m,following,rest,more))


def rooted_with_continuation_roster(s:Setting,base:Memory,own:Fn[Nat,Flags],r:Roots,
        frame:Ptr,wait:Ptr,handle:Ptr,stopped:Eq[s.w.stopped,True],has_frame:Eq[s.k.words(7),Link(frame)],
        has_wait:Eq[s.k.words(8),Link(wait)],has_handle:Eq[s.k.words(3),Link(handle)],
        pins:Listed[s,base,own,r.pins],stack:StackFrames[s.k,base,s.w.frames,r.stack],frames:Frames[s.k,base,frame,r.frames],
        continuations:Continuations[s.k,base,wait,r.waiting],handles:Handles[s.k,base,handle,r.handles])->Rooted[s,base,own,r]:
    return Rooting(frame,wait,handle,stopped,has_frame,has_wait,has_handle,pins,stack,frames,
        continuation_frames(s.k,base,wait,r.waiting,continuations),handles)
