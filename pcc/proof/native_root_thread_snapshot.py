"""Flatten the actual stopped thread record chain into the marker's roots."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data,Fn,nonneg
from pcc.proof.prelude import Eq,Cons,Nil,List,Maybe,subst,sym
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Count,Flags
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_frames import StackFrames,NoStack
from pcc.proof.collector_runtime import Rooted,Rooting,Roots,Listed
from pcc.proof.collector_roots import Frames
from pcc.proof.collector_root_model import Handles
from pcc.proof.collector_worklist import Setting
from pcc.proof.native_root_frame_roster import (LocalRow,ArenaRoster,ExplicitChain,join,join_stack,
    thread_ptrs,thread_groups,thread_stack)


class ThreadRow(Data):pass
@dataclass(frozen=True)
class Thread(ThreadRow):
    owner:Nat
    local:List[LocalRow]
    explicit:List[Ptr]
    groups:List[List[List[Maybe[Nat]]]]


def all_ptrs(rows:List[ThreadRow])->List[Ptr]:
    match rows:
        case Nil():return Nil()
        case Cons(row,rest):return join(thread_ptrs(row.local,row.explicit),all_ptrs(rest))


def all_groups(rows:List[ThreadRow])->List[List[List[Maybe[Nat]]]]:
    match rows:
        case Nil():return Nil()
        case Cons(row,rest):return join(thread_groups(row.local,row.groups),all_groups(rest))


class ThreadChain[k:Layout,m:Memory,p:Ptr,rows:List[ThreadRow]](Data):pass
@dataclass(frozen=True)
class NoThreads[k:Layout,m:Memory](ThreadChain[k,m,Null(),Nil()]):pass

@dataclass(frozen=True)
class ThreadRecord[k:Layout,m:Memory,b:Nat,d:Nat,owner:Nat,local:List[LocalRow],
        explicit:List[Ptr],groups:List[List[List[Maybe[Nat]]]],rest:List[ThreadRow]](
        ThreadChain[k,m,At(b,d),Cons(Thread(owner,local,explicit,groups),rest)]):
    following:Ptr
    arena:Ptr
    native:Ptr
    has_following:Eq[m.heap(b)(d),Link(following)]
    has_owner:Eq[m.heap(b)(d+8),Count(nonneg(owner))]
    has_arena:Eq[m.heap(b)(d+72),Link(arena)]
    has_native:Eq[m.heap(b)(d+208),Link(native)]
    locals_:ArenaRoster[k,m,arena,owner,local]
    explicit_:ExplicitChain[k,m,native,owner,explicit,groups]
    more:ThreadChain[k,m,following,rest]


def native_roster(k:Layout,m:Memory,p:Ptr,rows:List[ThreadRow],
        chain:ThreadChain[k,m,p,rows])->StackFrames[k,m,all_ptrs(rows),all_groups(rows)]:
    match rows,chain:
        case Nil(),NoThreads():return NoStack()
        case Cons(Thread(owner,local,explicit,groups),rest),ThreadRecord(following,arena,native,has_following,has_owner,has_arena,has_native,locals_,explicit_,more):
            return join_stack(k,m,thread_ptrs(local,explicit),thread_groups(local,groups),all_ptrs(rest),all_groups(rest),
                thread_stack(k,m,arena,native,owner,local,explicit,groups,locals_,explicit_),
                native_roster(k,m,following,rest,more))


def rooted_from_native_roster(s:Setting,base:Memory,own:Fn[Nat,Flags],r:Roots,
        frame:Ptr,wait:Ptr,handle:Ptr,stopped:Eq[s.w.stopped,True],
        has_frame:Eq[s.k.words(7),Link(frame)],has_wait:Eq[s.k.words(8),Link(wait)],
        has_handle:Eq[s.k.words(3),Link(handle)],pins:Listed[s,base,own,r.pins],
        frames:Frames[s.k,base,frame,r.frames],waiting:Frames[s.k,base,wait,r.waiting],
        handles:Handles[s.k,base,handle,r.handles],thread_head:Ptr,rows:List[ThreadRow],
        roster:ThreadChain[s.k,base,thread_head,rows],
        same_frames:Eq[s.w.frames,all_ptrs(rows)],same_groups:Eq[r.stack,all_groups(rows)])->Rooted[s,base,own,r]:
    stack=subst(lambda ps:StackFrames[s.k,base,ps,r.stack],sym(same_frames),
        subst(lambda groups:StackFrames[s.k,base,all_ptrs(rows),groups],sym(same_groups),
            native_roster(s.k,base,thread_head,rows,roster)))
    return Rooting(frame,wait,handle,stopped,has_frame,has_wait,has_handle,pins,stack,frames,waiting,handles)
