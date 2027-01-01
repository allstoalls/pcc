"""Assemble a fresh whole-view Rooted witness from the actual root rosters."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Fn,Pi,Bool
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Just,trans
from pcc.proof.memory import World,Memory,Cell,Flags,Ptr,At,Link,State
from pcc.proof.collector_refinement import Layout,no_flags
from pcc.proof.collection import Member,First,Later
from pcc.proof.materialized_census import (
    View,Valid,Registry,Links,LinkEnd,LinkHead,tracked,is_node,layout,view_head,
    as_batch,named_member,
)
from pcc.proof.collector_lists import Chain,ChainEnd,ChainNode,Own
from pcc.proof.collector_root_model import AnObject,Handles
from pcc.proof.collector_runtime import Listed,ByNodes,Rooted,Kinds
from pcc.proof.collector_recheck import setting
from pcc.proof.collector_batch import Whole
from pcc.proof.collector_roots import Frames
from pcc.proof.native_root_thread_snapshot import (
    ThreadRow,ThreadChain,all_ptrs,all_groups,rooted_from_native_roster,
)
from pcc.proof.continuation_root_roster import Continuations,continuation_frames


def pins_from_links(v:View,limit:Nat,words:Fn[Nat,Cell],m:Memory,own:Fn[Nat,Flags],
        items:List[Nat],links:Links[v,m,items],
        members:Pi[Nat,lambda q:Fn[Member[q,items],Eq[tracked(v,q),True]]],
        plain:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[is_node(v,q),False]]],
        flags:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(q)(12),State(own(q))]]])->Chain[
            layout(v,limit,words),m,own,view_head(v,items),as_batch(items)]:
    match items,links:
        case Nil(),LinkEnd():return ChainEnd()
        case Cons(q,rest),LinkHead(owner,next,more):
            live=members(q)(First())
            return ChainNode(At(q,0),view_head(v,rest),owner,next,AnObject(),Own(plain(q)(live),flags(q)(live)),
                pins_from_links(v,limit,words,m,own,rest,more,lambda u:lambda member:members(u)(Later(member)),plain,flags))




def whole_pins(w:World,v:View,limit:Nat,words:Fn[Nat,Cell],m:Memory,
        refs:Fn[Nat,List[Nat]],total:Fn[Nat,Nat],flags:Fn[Nat,Flags],left:Fn[Nat,Int],own:Fn[Nat,Flags],
        good:Valid[v,limit],links:Links[v,m,v.items],head:Eq[words(6),Link(view_head(v,v.items))],
        own_words:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(q)(12),State(own(q))]]])->Listed[
        setting(Whole(),w,layout(v,limit,words),m,refs,total,flags,no_flags(),left,v.items,as_batch(v.items)),
        m,own,as_batch(v.items)]:
    match good:
        case Registry(_,_,_,_,plain,_,exact):
            return ByNodes(view_head(v,v.items),Refl(),head,
                pins_from_links(v,limit,words,m,own,v.items,links,
                    lambda q:lambda member:trans(exact(q),named_member(q,v.items,member)),plain,own_words))


def whole_root_snapshot(w:World,v:View,limit:Nat,words:Fn[Nat,Cell],m:Memory,refs:Fn[Nat,List[Nat]],
        total:Fn[Nat,Nat],flags:Fn[Nat,Flags],left:Fn[Nat,Int],own:Fn[Nat,Flags],
        good:Valid[v,limit],links:Links[v,m,v.items],head:Eq[words(6),Link(view_head(v,v.items))],
        own_words:Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(q)(12),State(own(q))]]],
        frame:Ptr,wait:Ptr,handle:Ptr,stopped:Eq[w.stopped,True],
        has_frame:Eq[words(7),Link(frame)],has_wait:Eq[words(8),Link(wait)],has_handle:Eq[words(3),Link(handle)],
        legacy_groups:List[List[Maybe[Nat]]],continuation_groups:List[List[Maybe[Nat]]],handle_items:List[Maybe[Nat]],
        legacy:Frames[layout(v,limit,words),m,frame,legacy_groups],
        continuations:Continuations[layout(v,limit,words),m,wait,continuation_groups],
        handles:Handles[layout(v,limit,words),m,handle,handle_items],
        thread_head:Ptr,threads:List[ThreadRow],
        native:ThreadChain[layout(v,limit,words),m,thread_head,threads],
        same_frames:Eq[w.frames,all_ptrs(threads)])->Rooted[
            setting(Whole(),w,layout(v,limit,words),m,refs,total,flags,no_flags(),left,v.items,as_batch(v.items)),
            m,own,Kinds(as_batch(v.items),all_groups(threads),legacy_groups,continuation_groups,handle_items)]:
    s=setting(Whole(),w,layout(v,limit,words),m,refs,total,flags,no_flags(),left,v.items,as_batch(v.items))
    r=Kinds(as_batch(v.items),all_groups(threads),legacy_groups,continuation_groups,handle_items)
    return rooted_from_native_roster(s,m,own,r,frame,wait,handle,stopped,has_frame,has_wait,has_handle,
        whole_pins(w,v,limit,words,m,refs,total,flags,left,own,good,links,head,own_words),legacy,
        continuation_frames(layout(v,limit,words),m,wait,continuation_groups,continuations),
        handles,thread_head,threads,native,same_frames,Refl())
