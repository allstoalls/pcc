"""The actual subset marker obtains its candidate flags from source writes.

The observed concrete flag words agree with the projection of the actual
record insertion writes, and the current index agrees with the physical
lookup. The source-selected flag certificate now supplies the fresh
candidate condition instead of a separately asserted fresh predicate.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,Int,nonneg,suc,impossible,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,Nil,Cons,Just,Nothing,Unit,Inl,Inr,trans,cong,sym
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.memory import World,Memory,Flags,Bits,Out,At,Link,Count,Ptr,Null
from pcc.proof.collection import Edge,Member,or_cases
from pcc.proof.collector_batch import Whole,Subset,held_flag,turned,flags_after,length
from pcc.proof.collector_progress import room,seen
from pcc.proof.collector_refinement import Layout,Indexed,Reads,Scratched,Clear,chosen,no_flags
from pcc.proof.collector_runtime import Roots,Rooted,is_root,effort
from pcc.proof.collector_lists import Pairs,Pair_,NoPair,Stale
from pcc.proof.collector_walk import Details
from pcc.proof.collector_recheck import Judged,finalizer_ran,setting
from pcc.proof.collector_recompute import subset_marks
from pcc.proof.collector_selection import tests,selected_are_reclaimed
from pcc.proof.collector_select import picked
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.collector_verdict import graph,listed
from pcc.proof.collector_settle import Once
from pcc.proof.materialized_census import as_batch
from pcc.proof.gc_materialized_batch_once import selected_once,batch_among
from pcc.proof.gc_disposal_derived_contracts import exterior,exterior_no_internal
from pcc.proof.subset_prepare_source import Candidate,select
from pcc.proof.gc_subset_prepare_unique import object_rows,subset_objects_once


from pcc.proof.gc_actual_subset_mark import active_subset,source_candidate,source_items,pair_member_tracked,SubsetReady,actual_subset_mark
from pcc.proof.gc_subset_source_flags import written_flags,source_selected_flags

def node_ptr(value:Maybe[Nat])->Ptr:
    match value:
        case Nothing():return Null()
        case Just(v):return At(v,0)


def pointer_number(p:Ptr)->Nat:
    match p:
        case At(v,_):return v
        case _:return 0


def pointer_lookup(value:Maybe[Nat],n:Nat,hit:Eq[node_ptr(value),At(n,0)])->Eq[value,Just(n)]:
    match value:
        case Nothing():return impossible(hit)
        case Just(v):return cong(lambda q:Just(q),cong(pointer_number,hit))


def actual_subset_from_written_flags(w:World,k:Layout,m:Memory,hints:List[Candidate],current:Fn[Nat,Maybe[Nat]],
        owner:Fn[Nat,Maybe[Nat]],full:Fn[Nat,Bool],marked:Fn[Nat,Bool],refs:Fn[Nat,List[Nat]],total:Fn[Nat,Nat],
        flags:Fn[Nat,Flags],left:Fn[Nat,Int],every:List[Nat],external:List[Edge],b:Nat,o:Nat,spare:Nat,
        own:Fn[Nat,Flags],roots:Roots,index:Indexed[w,k],
        pairs:Eq[k.words(2),Link(At(b,o))],
        number:Eq[k.words(5),Count(nonneg(length(source_items(hints,current,owner,full,marked))))],
        records:Pairs[w,k,m,own,b,o,0,source_items(hints,current,owner,full,marked)],
        details:Details[w,k,m,refs,total,source_items(hints,current,owner,full,marked)],
        scratch:Scratched[k,active_subset(),flags,m,left],
        reads:Pi[Nat,lambda q:Fn[Eq[k.tracked(q),True],Reads[k,m,w.slots_of(At(q,0)),refs(q)]]],
        members:Pi[Nat,lambda q:Fn[Eq[k.tracked(q),True],Member[q,every]]],clear:Clear(k,m),top:Eq[k.limit,m.next],
        initial_bits:Fn[Nat,Flags],
        index_matches:Pi[Nat,lambda q:Eq[w.node_of(At(q,0)),node_ptr(current(q))]],
        observed_flags:Pi[Nat,lambda q:Fn[Eq[listed(q,source_items(hints,current,owner,full,marked)),True],
            Eq[flags(q),written_flags(select(hints,current,owner,full,marked).rows,initial_bits)(k.node(q))]]],
        rooted:Rooted[setting(Subset(),w,k,m,refs,total,flags,active_subset(),left,every,source_items(hints,current,owner,full,marked)),m,own,roots],
        enough:Eq[room(k,active_subset(),flags_after(Subset(),flags,source_items(hints,current,owner,full,marked)),every)
            +(length(source_items(hints,current,owner,full,marked))+effort(roots))<spare+suc(length(source_items(hints,current,owner,full,marked))),True])->SubsetReady[
        k,m,source_items(hints,current,owner,full,marked),refs,exterior(lambda q:listed(q,source_items(hints,current,owner,full,marked)),external),
        total,flags,lambda q:is_root(roots,own,q),recompute_reachability(spare+suc(length(source_items(hints,current,owner,full,marked))),w,m)]:
    items=source_items(hints,current,owner,full,marked)
    fresh:Pi[Nat,lambda q:Fn[Eq[listed(q,items),True],Eq[flags(q),source_candidate()]]]=lambda q:lambda here:trans(
        observed_flags(q)(here),source_selected_flags(hints,current,owner,full,marked,initial_bits,q,k.node(q),
            pointer_lookup(current(q),k.node(q),trans(sym(index_matches(q)),index.find(q)(
                pair_member_tracked(w,k,m,own,b,o,0,items,records,q,here)))),here))
    return actual_subset_mark(w,k,m,hints,current,owner,full,marked,refs,total,flags,left,every,external,b,o,spare,
        own,roots,index,pairs,number,records,details,scratch,reads,members,clear,top,fresh,rooted,enough)
