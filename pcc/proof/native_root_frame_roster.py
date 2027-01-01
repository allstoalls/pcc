"""Construct the stopped marker's native StackFrames from observed descriptors.

The actual per-thread walk visits the signed active local-ranges chain
(owned), the explicit frame previous-chain, then the local chain
(borrowed). Each local arena entry embeds one native descriptor and one
range. The physical facts below are stable-view witnesses; no detached
cursor or root slot is read after resuming the world.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Type,Nat,Int,Bool,nonneg,suc
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Inl,Inr,subst,sym
from pcc.proof.memory import Memory,Ptr,At,Null,Link,Count
from pcc.proof.collector_refinement import Layout,look,branch,otherwise
from pcc.proof.collector_frames import StackFrame,FullFrame,StackFrames,OnStack,NoStack
from pcc.proof.collector_native import Range,ARange,NoRange
from pcc.proof.collector_roots import many


class LocalRow(Data):pass
@dataclass(frozen=True)
class Local(LocalRow):
    address:Ptr
    signed:Int
    items:List[Maybe[Nat]]


def selected(row:LocalRow,borrowed:Bool)->Bool:
    return (row.signed<nonneg(0) and borrowed) or (nonneg(0)<row.signed and not borrowed)


def local_ptrs(rows:List[LocalRow],borrowed:Bool)->List[Ptr]:
    match rows:
        case Nil():return Nil()
        case Cons(row,rest):
            return Cons(row.address,local_ptrs(rest,borrowed)) if selected(row,borrowed) else local_ptrs(rest,borrowed)


def local_groups(rows:List[LocalRow],borrowed:Bool)->List[List[List[Maybe[Nat]]]]:
    match rows:
        case Nil():return Nil()
        case Cons(row,rest):
            return Cons(Cons(row.items,Nil()),local_groups(rest,borrowed)) if selected(row,borrowed) else local_groups(rest,borrowed)


class LocalChain[k:Layout,m:Memory,head:Ptr,owner:Nat,rows:List[LocalRow]](Data):pass
@dataclass(frozen=True)
class NoLocal[k:Layout,m:Memory,owner:Nat](LocalChain[k,m,Null(),owner,Nil()]):pass

@dataclass(frozen=True)
class LocalEntry[k:Layout,m:Memory,b:Nat,d:Nat,owner:Nat,z:Int,items:List[Maybe[Nat]],rest:List[LocalRow]](
        LocalChain[k,m,At(b,d),owner,Cons(Local(At(b,d),z,items),rest)]):
    following:Ptr
    slot:Ptr
    outside:Eq[k.is_node(b),False]
    next_word:Eq[m.heap(b)(d),Link(following)]
    table_word:Eq[m.heap(b)(d+8),Link(At(b,d+40))]
    used_word:Eq[m.heap(b)(d+16),Count(nonneg(1))]
    owner_word:Eq[m.heap(b)(d+32),Count(nonneg(owner))]
    slot_word:Eq[m.heap(b)(d+40),Link(slot)]
    count_word:Eq[m.heap(b)(d+48),Count(z)]
    range_:Range[k,m,slot,z,items]
    more:LocalChain[k,m,following,owner,rest]


def one_local(k:Layout,m:Memory,b:Nat,d:Nat,owner:Nat,z:Int,items:List[Maybe[Nat]],rest:List[LocalRow],
        entry:LocalChain[k,m,At(b,d),owner,Cons(Local(At(b,d),z,items),rest)])->StackFrame[k,m,At(b,d),Cons(items,Nil())]:
    match entry:
        case LocalEntry(following,slot,outside,next_word,table_word,used_word,owner_word,slot_word,count_word,range_,more):
            return FullFrame(b,d+40,outside,table_word,used_word,
                ARange(slot,z,outside,slot_word,count_word,range_,NoRange()))


def local_stack(k:Layout,m:Memory,head:Ptr,owner:Nat,rows:List[LocalRow],borrowed:Bool,
        chain:LocalChain[k,m,head,owner,rows])->StackFrames[k,m,local_ptrs(rows,borrowed),local_groups(rows,borrowed)]:
    match rows,chain:
        case Nil(),NoLocal():return NoStack()
        case Cons(Local(At(b,d),z,items),rest),LocalEntry(following,slot,outside,next_word,table_word,used_word,owner_word,slot_word,count_word,range_,more):
            tail=local_stack(k,m,following,owner,rest,borrowed,more)
            match look(selected(Local(At(b,d),z,items),borrowed)):
                case Inl(yes):
                    ptrs:Eq[local_ptrs(rows,borrowed),Cons(At(b,d),local_ptrs(rest,borrowed))]=branch(yes,Refl())
                    groups:Eq[local_groups(rows,borrowed),Cons(Cons(items,Nil()),local_groups(rest,borrowed))]=branch(yes,Refl())
                    return subst(lambda ps:StackFrames[k,m,ps,local_groups(rows,borrowed)],sym(ptrs),
                        subst(lambda gs:StackFrames[k,m,Cons(At(b,d),local_ptrs(rest,borrowed)),gs],sym(groups),
                            OnStack(one_local(k,m,b,d,owner,z,items,rest,chain),tail)))
                case Inr(no):
                    ptrs:Eq[local_ptrs(rows,borrowed),local_ptrs(rest,borrowed)]=otherwise(no,Refl())
                    groups:Eq[local_groups(rows,borrowed),local_groups(rest,borrowed)]=otherwise(no,Refl())
                    return subst(lambda ps:StackFrames[k,m,ps,local_groups(rows,borrowed)],sym(ptrs),
                        subst(lambda gs:StackFrames[k,m,local_ptrs(rest,borrowed),gs],sym(groups),tail))


class ArenaRoster[k:Layout,m:Memory,p:Ptr,owner:Nat,rows:List[LocalRow]](Data):pass
@dataclass(frozen=True)
class NoArena[k:Layout,m:Memory,owner:Nat](ArenaRoster[k,m,Null(),owner,Nil()]):pass
@dataclass(frozen=True)
class Arena[k:Layout,m:Memory,b:Nat,d:Nat,owner:Nat,rows:List[LocalRow]](ArenaRoster[k,m,At(b,d),owner,rows]):
    head:Ptr
    has_owner:Eq[m.heap(b)(d+48),Count(nonneg(owner))]
    has_head:Eq[m.heap(b)(d+16),Link(head)]
    active:Eq[m.heap(b)(d+24),Count(nonneg(many(rows)))]
    chain:LocalChain[k,m,head,owner,rows]


def arena_stack(k:Layout,m:Memory,p:Ptr,owner:Nat,rows:List[LocalRow],borrowed:Bool,roster:ArenaRoster[k,m,p,owner,rows])->StackFrames[k,m,local_ptrs(rows,borrowed),local_groups(rows,borrowed)]:
    match roster:
        case NoArena():return NoStack()
        case Arena(head,has_owner,has_head,active,chain):return local_stack(k,m,head,owner,rows,borrowed,chain)


class ExplicitChain[k:Layout,m:Memory,p:Ptr,owner:Nat,frames:List[Ptr],groups:List[List[List[Maybe[Nat]]]]](Data):pass
@dataclass(frozen=True)
class NoExplicit[k:Layout,m:Memory,owner:Nat](ExplicitChain[k,m,Null(),owner,Nil(),Nil()]):pass
@dataclass(frozen=True)
class ExplicitFrame[k:Layout,m:Memory,b:Nat,d:Nat,owner:Nat,frames:List[Ptr],group:List[List[Maybe[Nat]]],groups:List[List[List[Maybe[Nat]]]]](
        ExplicitChain[k,m,At(b,d),owner,Cons(At(b,d),frames),Cons(group,groups)]):
    previous:Ptr
    has_previous:Eq[m.heap(b)(d),Link(previous)]
    has_owner:Eq[m.heap(b)(d+32),Count(nonneg(owner))]
    descriptor:StackFrame[k,m,At(b,d),group]
    more:ExplicitChain[k,m,previous,owner,frames,groups]


def explicit_stack(k:Layout,m:Memory,p:Ptr,owner:Nat,frames:List[Ptr],groups:List[List[List[Maybe[Nat]]]],
        chain:ExplicitChain[k,m,p,owner,frames,groups])->StackFrames[k,m,frames,groups]:
    match frames,groups,chain:
        case Nil(),Nil(),NoExplicit():return NoStack()
        case Cons(frame,rest),Cons(group,other),ExplicitFrame(previous,has_previous,has_owner,descriptor,more):
            return OnStack(descriptor,explicit_stack(k,m,previous,owner,rest,other,more))


def join[A:Type](a:List[A],b:List[A])->List[A]:
    match a:
        case Nil():return b
        case Cons(head,rest):return Cons(head,join(rest,b))


def join_stack(k:Layout,m:Memory,a:List[Ptr],ag:List[List[List[Maybe[Nat]]]],b:List[Ptr],bg:List[List[List[Maybe[Nat]]]],
        left:StackFrames[k,m,a,ag],right:StackFrames[k,m,b,bg])->StackFrames[k,m,join(a,b),join(ag,bg)]:
    match a,ag,left:
        case Nil(),Nil(),NoStack():return right
        case Cons(p,rest),Cons(group,tail),OnStack(frame,more):
            return OnStack(frame,join_stack(k,m,rest,tail,b,bg,more,right))


def thread_ptrs(local:List[LocalRow],explicit:List[Ptr])->List[Ptr]:
    return join(local_ptrs(local,False),join(explicit,local_ptrs(local,True)))


def thread_groups(local:List[LocalRow],explicit:List[List[List[Maybe[Nat]]]])->List[List[List[Maybe[Nat]]]]:
    return join(local_groups(local,False),join(explicit,local_groups(local,True)))


def thread_stack(k:Layout,m:Memory,arena:Ptr,explicit_head:Ptr,owner:Nat,local:List[LocalRow],
        frames:List[Ptr],groups:List[List[List[Maybe[Nat]]]],
        locals_:ArenaRoster[k,m,arena,owner,local],explicit:ExplicitChain[k,m,explicit_head,owner,frames,groups])->StackFrames[
        k,m,thread_ptrs(local,frames),thread_groups(local,groups)]:
    a=arena_stack(k,m,arena,owner,local,False,locals_)
    b=explicit_stack(k,m,explicit_head,owner,frames,groups,explicit)
    c=arena_stack(k,m,arena,owner,local,True,locals_)
    return join_stack(k,m,local_ptrs(local,False),local_groups(local,False),
        join(frames,local_ptrs(local,True)),join(groups,local_groups(local,True)),a,
        join_stack(k,m,frames,groups,local_ptrs(local,True),local_groups(local,True),b,c))
