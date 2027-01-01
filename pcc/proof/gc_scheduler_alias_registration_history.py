"""Source evidence for a cached borrowed registration in an ownership run."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg
from pcc.proof.prelude import Eq,List,Maybe,And,Tt
from pcc.proof.memory import World,Memory,Flags,Ptr,At,Null,Global,Link,Count,Done,cell
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.collector_root_model import Handles
from pcc.proof.scheduler_roster_bridge import RosterEdit
from pcc.proof.scheduler_roster import registered,request_word
from pcc.proof.scheduler_roster_source import pcc_gc_scheduler_root_register_handle
from pcc.proof.heap_safety import Heap,Sound,Run,Root,Then,Stop,perform
from pcc.proof.gc_scheduler_alias_withdrawal import handles_changed
from pcc.proof.gc_scheduler_alias_registration import cached_borrow_registration


class CachedRegistration[h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],new_roster:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class CachedAdd[h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],new_roster:List[Maybe[Nat]]](
        CachedRegistration[h,v,roots,own,new_roster]):
    w:World
    k:Layout
    m:Memory
    head:Ptr
    node:Nat
    following:Ptr
    n:Nat
    sb:Nat
    so:Nat
    pending:Bool
    live:Eq[h.live(v),True]
    credit:Eq[1<=h.counts(v),True]
    root_bits:Pi[Nat,lambda q:Eq[h.rooted(q),is_root(roots,own,q)]]
    path:RosterEdit[k,m,head,node,Null(),At(sb,so),roots.handles,new_roster,True]
    positive:Eq[0<n,True]
    bounded:Eq[n<=64,True]
    cache_head:Eq[cell(m,Global(11),0),Link(At(node,0))]
    cache_count:Eq[cell(m,Global(12),0),Count(nonneg(n))]
    cache_link:Eq[cell(m,At(node,24),0),Link(following)]
    vacant:Eq[cell(m,At(node,0),0),Link(Null())]
    actual:Eq[m.heap(sb)(so),Link(At(v,0))]
    cycle:Eq[cell(m,Global(10),0),Count(request_word(pending))]


def cache_registration_run(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],new_roster:List[Maybe[Nat]],
        proof:CachedRegistration[h,v,roots,own,new_roster])->Run[h,perform(h,Root(v))]:
    return Then(Root(v),proof.live,Stop())


def cache_registration_verified(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],new_roster:List[Maybe[Nat]],
        proof:CachedRegistration[h,v,roots,own,new_roster],good:Sound[h])->And[
        Eq[pcc_gc_scheduler_root_register_handle(proof.w,proof.m,At(proof.sb,proof.so)),
            Done(registered(proof.m,proof.node,proof.following,proof.n,At(proof.sb,proof.so),proof.pending),At(proof.node,0))],
        And[Eq[registered(proof.m,proof.node,proof.following,proof.n,At(proof.sb,proof.so),proof.pending).heap(proof.sb)(proof.so),Link(At(v,0))],
        And[Handles[proof.k,registered(proof.m,proof.node,proof.following,proof.n,At(proof.sb,proof.so),proof.pending),proof.head,new_roster],
        And[Sound[perform(h,Root(v))],And[Eq[perform(h,Root(v)).counts(v),h.counts(v)],
        Pi[Nat,lambda q:Eq[perform(h,Root(v)).rooted(q),is_root(handles_changed(roots,new_roster),own,q)]]]]]]]:
    return cached_borrow_registration(proof.w,proof.k,proof.m,proof.head,proof.node,proof.following,proof.n,proof.sb,proof.so,v,
        proof.pending,roots,own,new_roster,h,good,proof.credit,proof.root_bits,proof.path,proof.positive,proof.bounded,
        proof.cache_head,proof.cache_count,proof.cache_link,proof.vacant,proof.actual,proof.cycle)
