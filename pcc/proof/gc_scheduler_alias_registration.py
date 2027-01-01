"""The cached source registration adds one borrowed root alias.

The same physical roster zipper used by withdrawal identifies the new
alias. The new registration leaves the counted credit and pointed-to
word unchanged; its poststate, not an independent root bit, authorizes
the model Root transition.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,Nil,Cons,And,Both,Inl,Inr,Tt,cong,trans,sym
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.memory import World,Memory,Ptr,At,Null,Global,Link,Count,Done,Flags,cell,same_ptr
from pcc.proof.collector_refinement import Layout,look
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.collector_root_model import Handles
from pcc.proof.scheduler_roster_bridge import RosterEdit,KeepNode,EditNode,RealSlot,roster_after_register,inverse_path
from pcc.proof.scheduler_roster import registered,register_result,registered_other,registered_link,request_word
from pcc.proof.scheduler_roster_source import pcc_gc_scheduler_root_register_handle
from pcc.proof.heap_safety import Heap,Sound,Run,Then,Stop,Root,perform,run_good
from pcc.proof.gc_snapshot_owner_agreement import counted_live
from pcc.proof.gc_scheduler_alias_withdrawal import (handles_changed,removal_owner_named,removal_other_names,
    named_by_handles,other_root_unchanged,reversed_false)


def addition_slot_separation(k:Layout,m:Memory,p:Ptr,h:Nat,sb:Nat,so:Nat,
        before:List[Maybe[Nat]],after:List[Maybe[Nat]],path:RosterEdit[k,m,p,h,Null(),At(sb,so),before,after,True])->And[
        Eq[same_ptr(At(sb,so),At(h,0)),False],Eq[same_ptr(At(sb,so),At(h,24)),False]]:
    match p,before,after,path:
        case At(_,0),Cons(_,rest),Cons(_,newer),KeepNode(_,next,_,_,_,_,_,more):
            return addition_slot_separation(k,m,next,h,sb,so,rest,newer,more)
        case At(_,0),Cons(_, _),Cons(_, _),EditNode(_,_,_,_,_,RealSlot(_,_,_,_,away0,away24),_):
            return Both(away0,away24)


def added_root_bits(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],after:List[Maybe[Nat]],
        old:Pi[Nat,lambda q:Eq[h.rooted(q),is_root(roots,own,q)]],
        added:Eq[is_root(handles_changed(roots,after),own,v),True],
        others:Pi[Nat,lambda q:Fn[Eq[q==v,False],Eq[is_root(roots,own,q),is_root(handles_changed(roots,after),own,q)]]],
        q:Nat)->Eq[perform(h,Root(v)).rooted(q),is_root(handles_changed(roots,after),own,q)]:
    match look(v==q):
        case Inl(same):
            match nat_eq_true(v,q,same):
                case Refl():return rewrite(nat_eq_refl(v),sym(added))
        case Inr(no):return rewrite(no,trans(old(q),others(q)(reversed_false(v,q,no))))


def cached_borrow_registration(w:World,k:Layout,m:Memory,head:Ptr,hnd:Nat,following:Ptr,n:Nat,
        sb:Nat,so:Nat,v:Nat,pending:Bool,root_roster:Roots,own:Fn[Nat,Flags],after:List[Maybe[Nat]],heap:Heap,good:Sound[heap],
        credit:Eq[1<=heap.counts(v),True],
        root_bits:Pi[Nat,lambda q:Eq[heap.rooted(q),is_root(root_roster,own,q)]],
        path:RosterEdit[k,m,head,hnd,Null(),At(sb,so),root_roster.handles,after,True],
        positive:Eq[0<n,True],bounded:Eq[n<=64,True],cache_head:Eq[cell(m,Global(11),0),Link(At(hnd,0))],
        cache_count:Eq[cell(m,Global(12),0),Count(nonneg(n))],cache_link:Eq[cell(m,At(hnd,24),0),Link(following)],
        vacant:Eq[cell(m,At(hnd,0),0),Link(Null())],actual:Eq[m.heap(sb)(so),Link(At(v,0))],
        cycle:Eq[cell(m,Global(10),0),Count(request_word(pending))])->And[
        Eq[pcc_gc_scheduler_root_register_handle(w,m,At(sb,so)),
            Done(registered(m,hnd,following,n,At(sb,so),pending),At(hnd,0))],
        And[Eq[registered(m,hnd,following,n,At(sb,so),pending).heap(sb)(so),Link(At(v,0))],
        And[Handles[k,registered(m,hnd,following,n,At(sb,so),pending),head,after],
        And[Sound[perform(heap,Root(v))],And[Eq[perform(heap,Root(v)).counts(v),heap.counts(v)],
        Pi[Nat,lambda q:Eq[perform(heap,Root(v)).rooted(q),is_root(handles_changed(root_roster,after),own,q)]]]]]]]:
    updated=registered(m,hnd,following,n,At(sb,so),pending)
    kept=registered_other(m,hnd,following,n,At(sb,so),pending)
    away=addition_slot_separation(k,m,head,hnd,sb,so,root_roster.handles,after,path)
    actual_after=trans(kept(sb)(so)(away.left)(away.right),actual)
    reverse=inverse_path(k,m,updated,head,hnd,Null(),At(sb,so),root_roster.handles,after,True,path,
        kept,registered_link(m,hnd,following,n,At(sb,so),pending))
    had=removal_owner_named(k,updated,head,hnd,sb,so,v,after,root_roster.handles,reverse,actual_after)
    old_other:Pi[Nat,lambda q:Fn[Eq[q==v,False],Eq[is_root(root_roster,own,q),
        is_root(handles_changed(root_roster,after),own,q)]]]=lambda q:lambda no:other_root_unchanged(root_roster,own,after,q,
            sym(removal_other_names(k,updated,head,hnd,sb,so,v,q,after,root_roster.handles,True,reverse,actual_after,no)))
    run:Run[heap,perform(heap,Root(v))]=Then(Root(v),counted_live(heap,v,good,credit),Stop())
    return Both(register_result(w,m,hnd,following,n,sb,so,pending,positive,bounded,cache_head,cache_count,cache_link,vacant,cycle),
        Both(actual_after,Both(roster_after_register(k,m,head,hnd,following,n,At(sb,so),pending,root_roster.handles,after,path),
            Both(run_good(heap,perform(heap,Root(v)),run,good),Both(Refl(),lambda q:added_root_bits(heap,v,root_roster,own,after,
                root_bits,named_by_handles(handles_changed(root_roster,after),own,v,had),old_other,q))))))
