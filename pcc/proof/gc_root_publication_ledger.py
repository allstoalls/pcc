"""Preserve exact physical counted-root credit multiplicities across publication.

The old and new values are both ordinary live managed objects, different
at this source cut. The incoming temporary credit already exists. The
displaced credit becomes a temporary until the later drop. No change to
heap edges or header counts is attributed to the slot store itself.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type
from pcc.proof.prelude import Eq,And,Both,List,Nil,cong,trans,sym
from pcc.proof.memory import Memory,Slot,At,Link,same_ptr
from pcc.proof.collection import inside,tally,Edge
from pcc.proof.collector_verdict import from_object,join
from pcc.proof.collector_refinement import Layout,Reads
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_field_reads_publication import Rebound,rebound_reads,count_rebound
from pcc.proof.root_publication_word_source import published_root


def all_sources(_:Nat)->Bool:
    return True


def credits(refs:List[Nat],temporary:Nat,other:Fn[Nat,Nat],q:Nat)->Nat:
    return tally(temporary==q,inside(all_sources,join(from_object(0,refs),Nil()),q))+other(q)


def Ledger(h:Heap,refs:List[Nat],temporary:Nat,other:Fn[Nat,Nat])->Type:
    return Pi[Nat,lambda q:Eq[h.owners(q),credits(refs,temporary,other,q)]]


def publication_ledger(h:Heap,k:Layout,m:Memory,b:Nat,o:Nat,old:Nat,new:Nat,
        slots:List[Slot],xs:List[Nat],ys:List[Nat],edit:Rebound[k,m,b,o,old,new,slots,xs,ys],
        other:Fn[Nat,Nat],prior:Ledger(h,xs,new,other))->Ledger(h,ys,old,other):
    return lambda q:trans(prior(q),cong(lambda n:n+other(q),
        sym(count_rebound(k,m,b,o,old,new,slots,xs,ys,edit,0,all_sources,q,Nil()))))


def root_counts_unchanged(h:Heap,m:Memory,b:Nat,o:Nat,new:Nat,words:CountWords(h,m),
        apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(b,o)),False]]])->CountWords(h,published_root(m,b,o,new)):
    return lambda q:lambda live:trans(put_away(m,b,o,Link(At(new,0)),q,0,apart(q)(live)),words(q)(live))


def actual_root_publication(h:Heap,k:Layout,m:Memory,b:Nat,o:Nat,old:Nat,new:Nat,
        slots:List[Slot],xs:List[Nat],ys:List[Nat],edit:Rebound[k,m,b,o,old,new,slots,xs,ys],
        other:Fn[Nat,Nat],prior:Ledger(h,xs,new,other),words:CountWords(h,m),good:Sound[h],
        different:Eq[old==new,False],apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(b,o)),False]]])->And[
            And[Reads[k,m,slots,xs],Reads[k,published_root(m,b,o,new),slots,ys]],
            And[Sound[h],And[CountWords(h,published_root(m,b,o,new)),Ledger(h,ys,old,other)]]]:
    return Both(rebound_reads(k,m,b,o,old,new,slots,xs,ys,edit),
        Both(good,Both(root_counts_unchanged(h,m,b,o,new,words,apart),
            publication_ledger(h,k,m,b,o,old,new,slots,xs,ys,edit,other,prior))))
