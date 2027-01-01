"""Cached handle edits advance the actual physical root and registry history.

The two cache-node words change, but the old and new first words are
both links, not dead storage. No counted object header can be that
cache word (it must be Count rather than Link). The actual source
registration/withdrawal preserves object counts, physical residency
and reference edges while updating the root roster.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,And,Both,List,Maybe,Inl,Inr,trans,sym,cong,subst
from pcc.proof.memory import Memory,Ptr,Flags,At,Null,Link,Count,Cell,is_gone
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.collection import Edge,inside
from pcc.proof.heap_safety import Heap,Root,perform
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.scheduler_roster import registered,unregistered,registered_other,unregistered_other,registered_link,unregistered_link,OtherWords
from pcc.proof.gc_scheduler_alias_registration_history import CachedRegistration,cache_registration_verified
from pcc.proof.gc_scheduler_alias_history import CachedWithdrawal,after_withdrawal,cache_withdrawal_verified
from pcc.proof.gc_scheduler_alias_withdrawal import handles_changed,withdrawn_heap
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_source_mutator_history import SourceHistory,NoSteps,CachedBorrowRegistration,CachedBorrowWithdrawal
from pcc.proof.gc_registry_source_history import Image,RegistryHistory,Next,Stop,HeaderFrame,step_residents
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation,JointObserved
from pcc.proof.gc_ordinary_physical_history import Observed
from pcc.proof.managed_registry_heap import physical_live


def frame_link(m:Memory,nxt:Memory,node:Nat,old:Ptr,new:Ptr,was:Eq[m.heap(node)(0),Link(old)],
        now:Eq[nxt.heap(node)(0),Link(new)],other:OtherWords(m,nxt,node),keys:Fn[Nat,Nat],key:Nat)->Eq[
            physical_live(nxt,keys,key),physical_live(m,keys,key)]:
    match look(keys(key)==node):
        case Inl(yes):
            same=nat_eq_true(keys(key),node,yes)
            both:Eq[not is_gone(nxt.heap(node)(0)),not is_gone(m.heap(node)(0))]=trans(
                cong(lambda c:not is_gone(c),now),sym(cong(lambda c:not is_gone(c),was)))
            return subst(lambda q:Eq[not is_gone(nxt.heap(q)(0)),not is_gone(m.heap(q)(0))],sym(same),both)
        case Inr(no):
            return cong(lambda c:not is_gone(c),other(keys(key))(0)(rewrite(no,Refl()))(Refl()))


def live_count_apart(h:Heap,m:Memory,node:Nat,old:Ptr,was:Eq[m.heap(node)(0),Link(old)],
        words:CountWords(h,m),q:Nat,live:Eq[h.live(q),True])->Eq[q==node,False]:
    match look(q==node):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(q,node,yes):
                case Refl():
                    clash:Eq[Count(nonneg(h.counts(node))),Link(old)]=trans(sym(words(node)(live)),was)
                    return impossible(clash)


def frame_count(h:Heap,m:Memory,nxt:Memory,node:Nat,old:Ptr,was:Eq[m.heap(node)(0),Link(old)],
        words:CountWords(h,m),other:OtherWords(m,nxt,node),q:Nat,live:Eq[h.live(q),True])->Eq[nxt.heap(q)(0),Count(nonneg(h.counts(q))) ]:
    apart=live_count_apart(h,m,node,old,was,words,q,live)
    return trans(other(q)(0)(rewrite(apart,Refl()))(Refl()),words(q)(live))


def withdraw_lives(h:Heap,v:Nat,still:Bool,q:Nat)->Eq[withdrawn_heap(h,v,still).live(q),h.live(q)]:
    match still:
        case True:return Refl()
        case False:return Refl()


def withdraw_counts(h:Heap,v:Nat,still:Bool,q:Nat)->Eq[withdrawn_heap(h,v,still).counts(q),h.counts(q)]:
    match still:
        case True:return Refl()
        case False:return Refl()


def withdraw_edges(h:Heap,v:Nat,still:Bool)->Eq[withdrawn_heap(h,v,still).edges,h.edges]:
    match still:
        case True:return Refl()
        case False:return Refl()


def add_memory(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],roster:List[Maybe[Nat]],proof:CachedRegistration[h,v,roots,own,roster])->Memory:
    return registered(proof.m,proof.node,proof.following,proof.n,At(proof.sb,proof.so),proof.pending)


def remove_memory(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],roster:List[Maybe[Nat]],proof:CachedWithdrawal[h,v,roots,own,roster])->Memory:
    return unregistered(proof.m,proof.node,proof.cache,proof.n,proof.pending)


def registered_observed(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],roster:List[Maybe[Nat]],
        proof:CachedRegistration[h,v,roots,own,roster],keys:Fn[Nat,Nat],read:Fn[Nat,Nat],edges:List[Edge],
        prior:JointObservation[h,Image(proof.m,keys,read),edges])->And[
            JointObservation[perform(h,Root(v)),Image(add_memory(h,v,roots,own,roster,proof),keys,read),edges],
            And[SourceHistory[h,perform(h,Root(v))],RegistryHistory[Image(proof.m,keys,read),Image(add_memory(h,v,roots,own,roster,proof),keys,read)]]]:
    actual=cache_registration_verified(h,v,roots,own,roster,proof,prior.heap.good)
    nxt=add_memory(h,v,roots,own,roster,proof)
    slot=At(proof.sb,proof.so)
    other=registered_other(proof.m,proof.node,proof.following,proof.n,slot,proof.pending)
    frame:Pi[Nat,lambda k:Eq[physical_live(nxt,keys,k),physical_live(proof.m,keys,k)]]=lambda k:frame_link(proof.m,nxt,
        proof.node,Null(),slot,proof.vacant,registered_link(proof.m,proof.node,proof.following,proof.n,slot,proof.pending),other,keys,k)
    words:CountWords(perform(h,Root(v)),nxt)=lambda q:lambda live:frame_count(h,proof.m,nxt,proof.node,Null(),
        proof.vacant,prior.heap.words,other,q,live)
    action=HeaderFrame(nxt)
    return Both(JointObserved(Observed(actual.right.right.right.left,words,prior.heap.graph),
        step_residents(Image(proof.m,keys,read),action,frame,prior.resident)),
        Both(CachedBorrowRegistration(v,roots,own,roster,proof,NoSteps()),Next(action,frame,Stop())))


def unregistered_observed(h:Heap,v:Nat,roots:Roots,own:Fn[Nat,Flags],roster:List[Maybe[Nat]],
        proof:CachedWithdrawal[h,v,roots,own,roster],keys:Fn[Nat,Nat],read:Fn[Nat,Nat],edges:List[Edge],
        prior:JointObservation[h,Image(proof.m,keys,read),edges])->And[
            JointObservation[after_withdrawal(h,v,roots,own,roster),Image(remove_memory(h,v,roots,own,roster,proof),keys,read),edges],
            And[SourceHistory[h,after_withdrawal(h,v,roots,own,roster)],
                RegistryHistory[Image(proof.m,keys,read),Image(remove_memory(h,v,roots,own,roster,proof),keys,read)]]]:
    actual=cache_withdrawal_verified(h,v,roots,own,roster,proof,prior.heap.good)
    nxt=remove_memory(h,v,roots,own,roster,proof)
    slot=At(proof.sb,proof.so)
    other=unregistered_other(proof.m,proof.node,proof.cache,proof.n,proof.pending)
    frame:Pi[Nat,lambda k:Eq[physical_live(nxt,keys,k),physical_live(proof.m,keys,k)]]=lambda k:frame_link(proof.m,nxt,
        proof.node,slot,Null(),proof.registered,unregistered_link(proof.m,proof.node,proof.cache,proof.n,proof.pending),other,keys,k)
    still=is_root(handles_changed(roots,roster),own,v)
    model=after_withdrawal(h,v,roots,own,roster)
    words:CountWords(model,nxt)=lambda q:lambda live:trans(frame_count(h,proof.m,nxt,proof.node,slot,proof.registered,
        prior.heap.words,other,q,trans(sym(withdraw_lives(h,v,still,q)),live)),cong(lambda n:Count(nonneg(n)),sym(withdraw_counts(h,v,still,q))))
    graph:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[inside(batch,edges,q),inside(batch,model.edges,q)]]]=lambda batch:lambda q:trans(
        prior.heap.graph(batch)(q),cong(lambda es:inside(batch,es,q),sym(withdraw_edges(h,v,still))))
    action=HeaderFrame(nxt)
    return Both(JointObserved(Observed(actual.right.right.right.left,words,graph),
        step_residents(Image(proof.m,keys,read),action,frame,prior.resident)),
        Both(CachedBorrowWithdrawal(v,roots,own,roster,proof,NoSteps()),Next(action,frame,Stop())))

from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement


def register_current(h:Heap,r:Registry,edges:List[Edge],v:Nat,roots:Roots,own:Fn[Nat,Flags],roster:List[Maybe[Nat]],
        proof:CachedRegistration[h,v,roots,own,roster],same:Eq[r.memory,proof.m],
        prior:JointObservation[h,r,edges])->And[
            JointObservation[perform(h,Root(v)),Image(add_memory(h,v,roots,own,roster,proof),r.block_of,r.read),edges],
            And[SourceHistory[h,perform(h,Root(v))],RegistryHistory[r,Image(add_memory(h,v,roots,own,roster,proof),r.block_of,r.read)]]]:
    match r:
        case Image(m,keys,read):
            match same:
                case Refl():return registered_observed(h,v,roots,own,roster,proof,keys,read,edges,prior)


def withdraw_current(h:Heap,r:Registry,edges:List[Edge],v:Nat,roots:Roots,own:Fn[Nat,Flags],roster:List[Maybe[Nat]],
        proof:CachedWithdrawal[h,v,roots,own,roster],same:Eq[r.memory,proof.m],
        prior:JointObservation[h,r,edges])->And[
            JointObservation[after_withdrawal(h,v,roots,own,roster),Image(remove_memory(h,v,roots,own,roster,proof),r.block_of,r.read),edges],
            And[SourceHistory[h,after_withdrawal(h,v,roots,own,roster)],
                RegistryHistory[r,Image(remove_memory(h,v,roots,own,roster,proof),r.block_of,r.read)]]]:
    match r:
        case Image(m,keys,read):
            match same:
                case Refl():return unregistered_observed(h,v,roots,own,roster,proof,keys,read,edges,prior)


def register_cell_frame(h:Heap,r:Registry,cells:CellTable,v:Nat,roots:Roots,own:Fn[Nat,Flags],roster:List[Maybe[Nat]],
        proof:CachedRegistration[h,v,roots,own,roster],same:Eq[r.memory,proof.m],
        agreement:CellAgreement(h,r.memory,cells))->CellAgreement(perform(h,Root(v)),add_memory(h,v,roots,own,roster,proof),cells):
    before:CellAgreement(h,proof.m,cells)=subst(lambda m:CellAgreement(h,m,cells),same,agreement)
    nxt=add_memory(h,v,roots,own,roster,proof)
    slot=At(proof.sb,proof.so)
    other=registered_other(proof.m,proof.node,proof.following,proof.n,slot,proof.pending)
    return lambda q:lambda known:Both(before(q)(known).left,trans(
        frame_link(proof.m,nxt,proof.node,Null(),slot,proof.vacant,
            registered_link(proof.m,proof.node,proof.following,proof.n,slot,proof.pending),other,cells.block,q),
        before(q)(known).right))


def withdraw_cell_frame(h:Heap,r:Registry,cells:CellTable,v:Nat,roots:Roots,own:Fn[Nat,Flags],roster:List[Maybe[Nat]],
        proof:CachedWithdrawal[h,v,roots,own,roster],same:Eq[r.memory,proof.m],
        agreement:CellAgreement(h,r.memory,cells))->CellAgreement(after_withdrawal(h,v,roots,own,roster),
    remove_memory(h,v,roots,own,roster,proof),cells):
    before:CellAgreement(h,proof.m,cells)=subst(lambda m:CellAgreement(h,m,cells),same,agreement)
    nxt=remove_memory(h,v,roots,own,roster,proof)
    slot=At(proof.sb,proof.so)
    other=unregistered_other(proof.m,proof.node,proof.cache,proof.n,proof.pending)
    still=is_root(handles_changed(roots,roster),own,v)
    return lambda q:lambda known:Both(trans(withdraw_lives(h,v,still,cells.block(q)),before(q)(known).left),
        trans(frame_link(proof.m,nxt,proof.node,slot,Null(),proof.registered,
            unregistered_link(proof.m,proof.node,proof.cache,proof.n,proof.pending),other,cells.block,q),before(q)(known).right))
