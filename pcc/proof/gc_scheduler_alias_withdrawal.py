"""Actual cached handle withdrawal preserves all remaining root aliases.

The runtime's thread-exit cache path removes a registration, not the
pointed-to object's counted credit. The source's finite roster edit
determines precisely which value disappeared. Other registered aliases,
including other root classes, therefore still mark the object. A model
Unroot transition is permitted only when that complete new roster no
longer names it. The caller supplies the stopped snapshot and borrowed
credit, not a decision to clear a root bitmap.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,impossible,rewrite,nonneg
from pcc.proof.prelude import Eq,Refl,List,Maybe,Nothing,Just,Nil,Cons,And,Both,Inl,Inr,Tt,Unit,trans,sym,cong,absurd
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.collector_refinement import Layout,look,or_right,bor_left,true_is_false
from pcc.proof.memory import World,Memory,Ptr,At,Null,Link,Count,Done,Global,Flags,cell,same_ptr
from pcc.proof.collector_root_model import Names,AnObject,NoObject,Handles,is_item,named
from pcc.proof.collector_runtime import Roots,Kinds,is_root
from pcc.proof.collector_lists import some_pinned
from pcc.proof.collector_frames import in_frames
from pcc.proof.collector_roots import in_groups
from pcc.proof.scheduler_roster_bridge import RosterEdit,RootWord,RealSlot,NoSlot,EndRoster,KeepNode,EditNode,roster_after_unregister
from pcc.proof.scheduler_roster import unregister_result,request_word,unregistered,unregistered_other
from pcc.proof.scheduler_roster_source import pcc_gc_scheduler_root_unregister_handle
from pcc.proof.heap_safety import Heap,Sound,Run,Stop,Then,Unroot,perform,run_good
from pcc.proof.gc_snapshot_owner_agreement import counted_live


def actual_named(k:Layout,m:Memory,h:Nat,sb:Nat,so:Nat,item:Maybe[Nat],v:Nat,
        word:RootWord[k,m,h,At(sb,so),item],actual:Eq[m.heap(sb)(so),Link(At(v,0))])->Eq[item,Just(v)]:
    match word:
        case RealSlot(q,_,stored,names,_,_):
            match trans(sym(stored),actual),names:
                case Refl(),AnObject():return Refl()
                case Refl(),NoObject(plain):return impossible(plain)


def removal_owner_named(k:Layout,m:Memory,p:Ptr,h:Nat,sb:Nat,so:Nat,v:Nat,
        before:List[Maybe[Nat]],after:List[Maybe[Nat]],path:RosterEdit[k,m,p,h,At(sb,so),Null(),before,after,True],
        actual:Eq[m.heap(sb)(so),Link(At(v,0))])->Eq[named(v,before),True]:
    match p,before,after,path:
        case At(b,0),Cons(first,rest),Cons(_,newer),KeepNode(_,next,_,_,_,_,_,more):
            return or_right(is_item(v,first),named(v,rest),
                removal_owner_named(k,m,next,h,sb,so,v,rest,newer,more,actual))
        case At(_,0),Cons(old,rest),Cons(_, _),EditNode(_,_,_,_,old_word,_,_):
            match actual_named(k,m,h,sb,so,old,v,old_word,actual):
                case Refl():return bor_left(v==v,named(v,rest),nat_eq_refl(v))


def removal_other_names(k:Layout,m:Memory,p:Ptr,h:Nat,sb:Nat,so:Nat,v:Nat,q:Nat,
        before:List[Maybe[Nat]],after:List[Maybe[Nat]],edited:Bool,
        path:RosterEdit[k,m,p,h,At(sb,so),Null(),before,after,edited],
        actual:Eq[m.heap(sb)(so),Link(At(v,0))],different:Eq[q==v,False])->Eq[named(q,before),named(q,after)]:
    match p,before,after,path:
        case Null(),Nil(),Nil(),EndRoster():return Refl()
        case At(_,0),Cons(first,rest),Cons(_,newer),KeepNode(_,next,_,_,_,_,_,more):
            return cong(lambda b:is_item(q,first) or b,
                removal_other_names(k,m,next,h,sb,so,v,q,rest,newer,edited,more,actual,different))
        case At(_,0),Cons(old,rest),Cons(_, _),EditNode(_,_,_,_,old_word,NoSlot(),_):
            match actual_named(k,m,h,sb,so,old,v,old_word,actual):
                case Refl():return cong(lambda b:b or named(q,rest),different)


def removal_slot_separation(k:Layout,m:Memory,p:Ptr,h:Nat,sb:Nat,so:Nat,
        before:List[Maybe[Nat]],after:List[Maybe[Nat]],path:RosterEdit[k,m,p,h,At(sb,so),Null(),before,after,True])->And[
        Eq[same_ptr(At(sb,so),At(h,0)),False],Eq[same_ptr(At(sb,so),At(h,24)),False]]:
    match p,before,after,path:
        case At(_,0),Cons(_,rest),Cons(_,newer),KeepNode(_,next,_,_,_,_,_,more):
            return removal_slot_separation(k,m,next,h,sb,so,rest,newer,more)
        case At(_,0),Cons(_, _),Cons(_, _),EditNode(_,_,_,_,RealSlot(_,_,_,_,away0,away24),_,_):
            return Both(away0,away24)


def handles_changed(r:Roots,after:List[Maybe[Nat]])->Roots:
    return Kinds(r.pins,r.stack,r.frames,r.waiting,after)


def named_by_handles(r:Roots,own:Fn[Nat,Flags],v:Nat,hit:Eq[named(v,r.handles),True])->Eq[is_root(r,own,v),True]:
    return or_right(some_pinned(own,v,r.pins),in_frames(v,r.stack) or
        (in_groups(v,r.frames) or (in_groups(v,r.waiting) or named(v,r.handles))),
        or_right(in_frames(v,r.stack),in_groups(v,r.frames) or (in_groups(v,r.waiting) or named(v,r.handles)),
            or_right(in_groups(v,r.frames),in_groups(v,r.waiting) or named(v,r.handles),
                or_right(in_groups(v,r.waiting),named(v,r.handles),hit))))


def other_root_unchanged(r:Roots,own:Fn[Nat,Flags],after:List[Maybe[Nat]],q:Nat,
        member:Eq[named(q,r.handles),named(q,after)])->Eq[
        is_root(r,own,q),is_root(handles_changed(r,after),own,q)]:
    return cong(lambda b:some_pinned(own,q,r.pins) or (in_frames(q,r.stack) or
        (in_groups(q,r.frames) or (in_groups(q,r.waiting) or b))),member)


def withdrawn_heap(h:Heap,v:Nat,still:Bool)->Heap:
    return h if still else perform(h,Unroot(v))


def withdrawn_run(h:Heap,v:Nat,still:Bool)->Run[h,withdrawn_heap(h,v,still)]:
    match still:
        case True:return Stop()
        case False:return Then(Unroot(v),Tt(),Stop())


def withdrawn_credit(h:Heap,v:Nat,still:Bool,good:Sound[h],credit:Eq[1<=h.counts(v),True])->And[
        Eq[withdrawn_heap(h,v,still).counts(v),h.counts(v)],Eq[withdrawn_heap(h,v,still).live(v),True]]:
    match still:
        case True:return Both(Refl(),counted_live(h,v,good,credit))
        case False:return Both(Refl(),counted_live(h,v,good,credit))


def reversed_false(v:Nat,q:Nat,no:Eq[v==q,False])->Eq[q==v,False]:
    match look(q==v):
        case Inr(different):return different
        case Inl(same):
            both=cong(lambda n:v==n,nat_eq_true(q,v,same))
            return absurd(true_is_false(v==q,trans(both,nat_eq_refl(v)),no))


def withdrawn_roots(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],after:List[Maybe[Nat]],
        old:Pi[Nat,lambda q:Eq[h.rooted(q),is_root(roots,own,q)]],
        had:Eq[is_root(roots,own,v),True],
        others:Pi[Nat,lambda q:Fn[Eq[q==v,False],Eq[is_root(roots,own,q),is_root(handles_changed(roots,after),own,q)]]],
        q:Nat)->Eq[withdrawn_heap(h,v,is_root(handles_changed(roots,after),own,v)).rooted(q),
            is_root(handles_changed(roots,after),own,q)]:
    match look(v==q):
        case Inl(same):
            match nat_eq_true(v,q,same):
                case Refl():
                    match look(is_root(handles_changed(roots,after),own,v)):
                        case Inl(yes):return rewrite(yes,trans(old(v),had))
                        case Inr(no):return rewrite(no,rewrite(nat_eq_refl(v),Refl()))
        case Inr(no):
            same=trans(old(q),others(q)(reversed_false(v,q,no)))
            match look(is_root(handles_changed(roots,after),own,v)):
                case Inl(yes):return rewrite(yes,same)
                case Inr(gone):return rewrite(gone,rewrite(no,same))


def cached_borrow_withdrawal(w:World,k:Layout,m:Memory,head:Ptr,hnd:Nat,cache:Ptr,n:Nat,
        sb:Nat,so:Nat,v:Nat,pending:Bool,root_roster:Roots,own:Fn[Nat,Flags],after:List[Maybe[Nat]],heap:Heap,good:Sound[heap],
        credit:Eq[1<=heap.counts(v),True],
        root_bits:Pi[Nat,lambda q:Eq[heap.rooted(q),is_root(root_roster,own,q)]],
        path:RosterEdit[k,m,head,hnd,At(sb,so),Null(),root_roster.handles,after,True],
        below:Eq[n<64,True],cache_head:Eq[cell(m,Global(11),0),Link(cache)],
        cache_count:Eq[cell(m,Global(12),0),Count(nonneg(n))],cache_link:Eq[cell(m,At(hnd,24),0),Link(Null())],
        registered:Eq[cell(m,At(hnd,0),0),Link(At(sb,so))],
        actual:Eq[m.heap(sb)(so),Link(At(v,0))],
        marked:Eq[cell(m,Global(9),0),Count(nonneg(1))],cycle:Eq[cell(m,Global(10),0),Count(request_word(pending))])->And[
        Eq[pcc_gc_scheduler_root_unregister_handle(w,m,At(hnd,0)),Done(unregistered(m,hnd,cache,n,pending),Tt())],
        And[Eq[unregistered(m,hnd,cache,n,pending).heap(sb)(so),Link(At(v,0))],
        And[Handles[k,unregistered(m,hnd,cache,n,pending),head,after],
        And[Sound[withdrawn_heap(heap,v,is_root(handles_changed(root_roster,after),own,v))],
        And[And[Eq[withdrawn_heap(heap,v,is_root(handles_changed(root_roster,after),own,v)).counts(v),heap.counts(v)],
                Eq[withdrawn_heap(heap,v,is_root(handles_changed(root_roster,after),own,v)).live(v),True]],
        Pi[Nat,lambda q:Eq[withdrawn_heap(heap,v,is_root(handles_changed(root_roster,after),own,v)).rooted(q),
            is_root(handles_changed(root_roster,after),own,q)]]]]]]]:
    still=is_root(handles_changed(root_roster,after),own,v)
    owner=removal_owner_named(k,m,head,hnd,sb,so,v,root_roster.handles,after,path,actual)
    away=removal_slot_separation(k,m,head,hnd,sb,so,root_roster.handles,after,path)
    return Both(unregister_result(w,m,hnd,cache,n,sb,so,pending,below,cache_head,cache_count,cache_link,registered,marked,cycle),
        Both(trans(unregistered_other(m,hnd,cache,n,pending)(sb)(so)(away.left)(away.right),actual),
        Both(roster_after_unregister(k,m,head,hnd,cache,n,At(sb,so),pending,root_roster.handles,after,path),
        Both(run_good(heap,withdrawn_heap(heap,v,still),withdrawn_run(heap,v,still),good),
        Both(withdrawn_credit(heap,v,still,good,credit),
            lambda q:withdrawn_roots(heap,v,root_roster,own,after,root_bits,named_by_handles(root_roster,own,v,owner),
                lambda u:lambda no:other_root_unchanged(root_roster,own,after,u,removal_other_names(k,m,head,hnd,sb,so,v,u,
                    root_roster.handles,after,True,path,actual,no)),q))))))
