"""Ordinary physical count/field publications keep exact allocation liveness.

The actual old and new words are non-Gone at every admitted write.
Consequently no registry key changes its physical storage-liveness
predicate during the ordinary ownership subhistory. This also covers
keys outside the counted model's active object set.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq,Refl,Inl,Inr,Cons,List,trans,sym,cong
from pcc.proof.arithmetic import band_left,band_right,nat_eq_true
from pcc.proof.memory import Memory,Cell,Count,Link,At,Slot,same_ptr,put,is_gone
from pcc.proof.collector_refinement import Layout,look
from pcc.proof.collection import Edge
from pcc.proof.collector_verdict import from_object,join
from pcc.proof.heap_safety import Heap,Acquire,Release,perform,run_good
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.refcount_word_history_source import retained_word,dropped_word
from pcc.proof.field_rebind_words_source import published_word
from pcc.proof.gc_refcount_word_agreement import actual_retaining_step,actual_nonterminal_drop_step
from pcc.proof.gc_field_publish_word_agreement import publish_state,publish_run,unchanged_header
from pcc.proof.gc_field_edge_agreement import prior_old_edge,actual_graph_publication
from pcc.proof.gc_field_reads_publication import Rebound,RebindHere,RebindWeak,RebindPlain,RebindStrong
from pcc.proof.gc_ordinary_physical_history import Observation,Observed,PhysicalHistory,PhysicalEnd,CountRetained,CountDropped,FieldPublished,RootPublished
from pcc.proof.managed_registry_heap import physical_live
from pcc.proof.gc_root_publication_ledger import root_counts_unchanged
from pcc.proof.root_publication_word_source import published_root


def same_storage_word(m:Memory,b:Nat,o:Nat,old:Cell,new:Cell,
        read:Eq[m.heap(b)(o),old],old_live:Eq[is_gone(old),False],new_live:Eq[is_gone(new),False],
        keys:Fn[Nat,Nat],key:Nat)->Eq[physical_live(put(m,At(b,o),0,new),keys,key),physical_live(m,keys,key)]:
    match look(same_ptr(At(keys(key),0),At(b,o))):
        case Inr(other):
            return cong(lambda c:not is_gone(c),put_away(m,b,o,new,keys(key),0,other))
        case Inl(same):
            match nat_eq_true(0,o,band_left(0==o,keys(key)==b,same)),nat_eq_true(keys(key),b,band_right(0==o,keys(key)==b,same)):
                case Refl(),Refl():
                    return trans(cong(lambda c:not is_gone(c),put_here(m,b,o,new)),
                        trans(cong(lambda b:not b,trans(new_live,sym(old_live))),sym(cong(lambda c:not is_gone(c),read))))


def actual_old_field(k:Layout,m:Memory,d:Nat,o:Nat,old:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,d,o,old,new,slots,xs,ys])->Eq[m.heap(d)(o),Link(At(old,0))]:
    match slots,edit:
        case Cons(_,tail),RebindHere(_,_,word,_):return word
        case Cons(_,tail),RebindWeak(_,rest):return actual_old_field(k,m,d,o,old,new,tail,xs,ys,rest)
        case Cons(_,tail),RebindPlain(_,_,_,_,_,_,rest):return actual_old_field(k,m,d,o,old,new,tail,xs,ys,rest)
        case Cons(_,tail),RebindStrong(_,_,_,_,rest):
            match xs,ys:
                case Cons(_,kids),Cons(_,next_kids):return actual_old_field(k,m,d,o,old,new,tail,kids,next_kids,rest)


from pcc.proof.runtime import nonneg,suc
from pcc.proof.prelude import monus


def history_storage_frame(h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,final_edges:List[Edge],
        before:Observation[h,m,edges],history:PhysicalHistory[h,m,edges,end,final,final_edges],
        keys:Fn[Nat,Nat],key:Nat)->Eq[physical_live(final,keys,key),physical_live(m,keys,key)]:
    match history:
        case PhysicalEnd():return Refl()
        case CountRetained(v,live,positive,nonwrap,rest):
            proved=actual_retaining_step(h,m,v,before.words,before.good,live,positive,nonwrap)
            cut=same_storage_word(m,v,0,Count(nonneg(h.counts(v))),Count(nonneg(suc(h.counts(v)))),
                before.words(v)(live),Refl(),Refl(),keys,key)
            after=history_storage_frame(perform(h,Acquire(v)),retained_word(m,v,h.counts(v)),edges,end,final,final_edges,
                Observed(proved.right.left,proved.right.right,before.graph),rest,keys,key)
            return trans(after,cut)
        case CountDropped(v,owned,nonterminal,rest):
            proved=actual_nonterminal_drop_step(h,m,v,before.words,before.good,owned,nonterminal)
            cut=same_storage_word(m,v,0,Count(nonneg(h.counts(v))),Count(nonneg(monus(h.counts(v),1))),
                proved.left,Refl(),Refl(),keys,key)
            after=history_storage_frame(perform(h,Release(v)),dropped_word(m,v,h.counts(v)),edges,end,final,final_edges,
                Observed(proved.right.left,proved.right.right,before.graph),rest,keys,key)
            return trans(after,cut)
        case RootPublished(k,d,o,old,new,slots,xs,ys,edit,other,ledger,different,apart,rest):
            cut=same_storage_word(m,d,o,Link(At(old,0)),Link(At(new,0)),
                actual_old_field(k,m,d,o,old,new,slots,xs,ys,edit),Refl(),Refl(),keys,key)
            words=root_counts_unchanged(h,m,d,o,new,before.words,apart)
            after=history_storage_frame(h,published_root(m,d,o,new),edges,end,final,final_edges,
                Observed(before.good,words,before.graph),rest,keys,key)
            return trans(after,cut)
        case FieldPublished(source,xs,more,shape,k,d,o,old,new,slots,ys,edit,live,credit,apart,rest):
            match shape:
                case Refl():
                    member=prior_old_edge(h,k,m,d,o,source,old,new,slots,xs,ys,edit,more,before.graph)
                    nxt=publish_state(h,source,old,new)
                    good=run_good(h,nxt,publish_run(h,source,old,new,live,member,credit),before.good)
                    words=unchanged_header(h,m,source,d,o,old,new,before.words,apart)
                    graph=actual_graph_publication(h,k,m,d,o,source,old,new,slots,xs,ys,edit,more,before.graph)
                    cut=same_storage_word(m,d,o,Link(At(old,0)),Link(At(new,0)),
                        actual_old_field(k,m,d,o,old,new,slots,xs,ys,edit),Refl(),Refl(),keys,key)
                    after=history_storage_frame(nxt,published_word(m,d,o,new),join(from_object(source,ys),more),end,final,final_edges,
                        Observed(good,words,graph),rest,keys,key)
                    return trans(after,cut)
