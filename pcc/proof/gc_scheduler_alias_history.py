"""A source-bound borrowed-registration step for the ownership history.

The transition index is determined by the surviving complete root roster.
No arbitrary unroot event is admitted: the witness includes the actual
old word, single cache roster edit, live borrow credit, current root bits,
and the completed source call's cache premises.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg
from pcc.proof.prelude import Eq,List,Maybe,And,Both,Tt
from pcc.proof.memory import World,Memory,Flags,Ptr,At,Null,Global,Link,Count,Done,cell
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.collector_root_model import Handles
from pcc.proof.scheduler_roster_bridge import RosterEdit
from pcc.proof.scheduler_roster import unregistered,request_word
from pcc.proof.scheduler_roster_source import pcc_gc_scheduler_root_unregister_handle
from pcc.proof.heap_safety import Heap,Sound,Run
from pcc.proof.gc_scheduler_alias_withdrawal import handles_changed,withdrawn_heap,withdrawn_run,cached_borrow_withdrawal


class CachedWithdrawal[h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],remaining:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class Cached[h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],remaining:List[Maybe[Nat]]](
        CachedWithdrawal[h,v,roots,own,remaining]):
    w:World
    k:Layout
    m:Memory
    head:Ptr
    node:Nat
    cache:Ptr
    n:Nat
    sb:Nat
    so:Nat
    pending:Bool
    credit:Eq[1<=h.counts(v),True]
    root_bits:Pi[Nat,lambda q:Eq[h.rooted(q),is_root(roots,own,q)]]
    path:RosterEdit[k,m,head,node,At(sb,so),Null(),roots.handles,remaining,True]
    below:Eq[n<64,True]
    cache_head:Eq[cell(m,Global(11),0),Link(cache)]
    cache_count:Eq[cell(m,Global(12),0),Count(nonneg(n))]
    cache_link:Eq[cell(m,At(node,24),0),Link(Null())]
    registered:Eq[cell(m,At(node,0),0),Link(At(sb,so))]
    actual:Eq[m.heap(sb)(so),Link(At(v,0))]
    marked:Eq[cell(m,Global(9),0),Count(nonneg(1))]
    cycle:Eq[cell(m,Global(10),0),Count(request_word(pending))]


def after_withdrawal(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],remaining:List[Maybe[Nat]])->Heap:
    return withdrawn_heap(h,v,is_root(handles_changed(roots,remaining),own,v))


def cache_withdrawal_run(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],remaining:List[Maybe[Nat]],
        witness:CachedWithdrawal[h,v,roots,own,remaining])->Run[h,after_withdrawal(h,v,roots,own,remaining)]:
    return withdrawn_run(h,v,is_root(handles_changed(roots,remaining),own,v))


def cache_withdrawal_verified(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],remaining:List[Maybe[Nat]],
        proof:CachedWithdrawal[h,v,roots,own,remaining],good:Sound[h])->And[
        Eq[pcc_gc_scheduler_root_unregister_handle(proof.w,proof.m,At(proof.node,0)),
            Done(unregistered(proof.m,proof.node,proof.cache,proof.n,proof.pending),Tt())],
        And[Eq[unregistered(proof.m,proof.node,proof.cache,proof.n,proof.pending).heap(proof.sb)(proof.so),Link(At(v,0))],
        And[Handles[proof.k,unregistered(proof.m,proof.node,proof.cache,proof.n,proof.pending),proof.head,remaining],
        And[Sound[after_withdrawal(h,v,roots,own,remaining)],
        And[And[Eq[after_withdrawal(h,v,roots,own,remaining).counts(v),h.counts(v)],
                Eq[after_withdrawal(h,v,roots,own,remaining).live(v),True]],
        Pi[Nat,lambda q:Eq[after_withdrawal(h,v,roots,own,remaining).rooted(q),
            is_root(handles_changed(roots,remaining),own,q)]]]]]]]:
    return cached_borrow_withdrawal(proof.w,proof.k,proof.m,proof.head,proof.node,proof.cache,proof.n,proof.sb,proof.so,v,
        proof.pending,roots,own,remaining,h,good,proof.credit,proof.root_bits,proof.path,proof.below,proof.cache_head,
        proof.cache_count,proof.cache_link,proof.registered,proof.actual,proof.marked,proof.cycle)
