"""Physical observation is preserved along admitted ordinary ownership steps.

This is a source-bound subhistory, not an exhaustive runtime trace. Ordinary
completed atomic retains and nonterminal drops and the middle locked field
publication are distinct transitions. Allocation, terminal release, callback
still need their own concrete physical transitions. A counted root
publication now preserves the actual slot ledger within this history.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,Type
from pcc.proof.prelude import Eq,Refl,And,Both,List,Tt
from pcc.proof.memory import Memory,Slot,At,same_ptr
from pcc.proof.collection import Edge,inside
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_verdict import from_object,join
from pcc.proof.heap_safety import Heap,Sound,Acquire,Release,perform,run_good
from pcc.proof.refcount_word_history_source import retained_word,dropped_word
from pcc.proof.field_rebind_words_source import published_word
from pcc.proof.gc_refcount_word_agreement import CountWords,actual_retaining_step,actual_nonterminal_drop_step
from pcc.proof.gc_field_publish_word_agreement import publish_state,publish_run,unchanged_header
from pcc.proof.gc_field_reads_publication import Rebound
from pcc.proof.gc_field_edge_agreement import prior_old_edge,actual_graph_publication
from pcc.proof.gc_source_mutator_history import SourceHistory,NoSteps,NextStep,Retain,Drop,PublishField,PublishRoot
from pcc.proof.gc_root_publication_ledger import Ledger,actual_root_publication
from pcc.proof.root_publication_word_source import published_root


def EdgeWords(h:Heap,edges:List[Edge])->Type:
    return Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[inside(batch,edges,q),inside(batch,h.edges,q)]]]


class Observation[h:Heap,m:Memory,edges:List[Edge]](Data):
    pass


@dataclass(frozen=True)
class Observed[h:Heap,m:Memory,edges:List[Edge]](Observation[h,m,edges]):
    good:Sound[h]
    words:CountWords(h,m)
    graph:EdgeWords(h,edges)


class PhysicalHistory[h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,final_edges:List[Edge]](Data):
    pass


@dataclass(frozen=True)
class PhysicalEnd[h:Heap,m:Memory,edges:List[Edge]](
        PhysicalHistory[h,m,edges,h,m,edges]):
    pass


@dataclass(frozen=True)
class CountRetained[h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,final_edges:List[Edge]](
        PhysicalHistory[h,m,edges,end,final,final_edges]):
    v:Nat
    live:Eq[h.live(v),True]
    positive:Eq[1<=h.counts(v),True]
    nonwrap:Eq[h.counts(v)<9223372036854775807,True]
    rest:PhysicalHistory[perform(h,Acquire(v)),retained_word(m,v,h.counts(v)),edges,end,final,final_edges]


@dataclass(frozen=True)
class CountDropped[h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,final_edges:List[Edge]](
        PhysicalHistory[h,m,edges,end,final,final_edges]):
    v:Nat
    owned:Eq[1<=h.owners(v),True]
    nonterminal:Eq[1<h.counts(v),True]
    rest:PhysicalHistory[perform(h,Release(v)),dropped_word(m,v,h.counts(v)),edges,end,final,final_edges]


@dataclass(frozen=True)
class FieldPublished[h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,final_edges:List[Edge]](
        PhysicalHistory[h,m,edges,end,final,final_edges]):
    source:Nat
    xs:List[Nat]
    more:List[Edge]
    shape:Eq[edges,join(from_object(source,xs),more)]
    k:Layout
    d:Nat
    o:Nat
    old:Nat
    new:Nat
    slots:List[Slot]
    ys:List[Nat]
    edit:Rebound[k,m,d,o,old,new,slots,xs,ys]
    live:Eq[h.live(source),True]
    credit:Eq[1<=h.owners(new),True]
    apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(d,o)),False]]]
    rest:PhysicalHistory[publish_state(h,source,old,new),published_word(m,d,o,new),
        join(from_object(source,ys),more),end,final,final_edges]


@dataclass(frozen=True)
class RootPublished[h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,final_edges:List[Edge]](
        PhysicalHistory[h,m,edges,end,final,final_edges]):
    k:Layout
    d:Nat
    o:Nat
    old:Nat
    new:Nat
    slots:List[Slot]
    xs:List[Nat]
    ys:List[Nat]
    edit:Rebound[k,m,d,o,old,new,slots,xs,ys]
    other:Fn[Nat,Nat]
    ledger:Ledger(h,xs,new,other)
    different:Eq[old==new,False]
    apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(d,o)),False]]]
    rest:PhysicalHistory[h,published_root(m,d,o,new),edges,end,final,final_edges]


def observed_history(h:Heap,m:Memory,edges:List[Edge],end:Heap,final:Memory,final_edges:List[Edge],
        before:Observation[h,m,edges],history:PhysicalHistory[h,m,edges,end,final,final_edges])->And[Observation[end,final,final_edges],SourceHistory[h,end]]:
    match history:
        case PhysicalEnd():return Both(before,NoSteps())
        case CountRetained(v,live,positive,nonwrap,rest):
            proved=actual_retaining_step(h,m,v,before.words,before.good,live,positive,nonwrap)
            after=observed_history(perform(h,Acquire(v)),retained_word(m,v,h.counts(v)),edges,end,final,final_edges,
                Observed(proved.right.left,proved.right.right,before.graph),rest)
            return Both(after.left,NextStep(Retain(v),live,after.right))
        case CountDropped(v,owned,nonterminal,rest):
            proved=actual_nonterminal_drop_step(h,m,v,before.words,before.good,owned,nonterminal)
            after=observed_history(perform(h,Release(v)),dropped_word(m,v,h.counts(v)),edges,end,final,final_edges,
                Observed(proved.right.left,proved.right.right,before.graph),rest)
            return Both(after.left,NextStep(Drop(v),owned,after.right))
        case RootPublished(k,d,o,old,new,slots,xs,ys,edit,other,ledger,different,apart,rest):
            cut=actual_root_publication(h,k,m,d,o,old,new,slots,xs,ys,edit,other,ledger,before.words,before.good,different,apart)
            after=observed_history(h,published_root(m,d,o,new),edges,end,final,final_edges,
                Observed(cut.right.left,cut.right.right.left,before.graph),rest)
            return Both(after.left,NextStep(PublishRoot(old,new),Tt(),after.right))
        case FieldPublished(source,xs,more,shape,k,d,o,old,new,slots,ys,edit,live,credit,apart,rest):
            match shape:
                case Refl():
                    member=prior_old_edge(h,k,m,d,o,source,old,new,slots,xs,ys,edit,more,before.graph)
                    nxt=publish_state(h,source,old,new)
                    good=run_good(h,nxt,publish_run(h,source,old,new,live,member,credit),before.good)
                    words=unchanged_header(h,m,source,d,o,old,new,before.words,apart)
                    graph=actual_graph_publication(h,k,m,d,o,source,old,new,slots,xs,ys,edit,more,before.graph)
                    after=observed_history(nxt,published_word(m,d,o,new),join(from_object(source,ys),more),end,final,final_edges,
                        Observed(good,words,graph),rest)
                    return Both(after.left,NextStep(PublishField(source,old,new),Both(live,Both(member,credit)),after.right))
