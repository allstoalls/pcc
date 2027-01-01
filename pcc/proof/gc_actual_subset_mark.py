"""The actual sanitized subset array feeds the source marker.

The input rows are not an independently assumed set. They are the exact
current-index revalidation of the address hints, deduplicated by the
source candidate bit. Physical Pairs supplies the observed array storage;
the successful source marker and selected row inherit its uniqueness.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,Int,nonneg,suc,impossible,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,Nil,Cons,Just,Nothing,Unit,Inl,Inr,trans,cong
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.memory import World,Memory,Flags,Bits,Out,At,Link,Count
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


def active_subset()->Flags:
    return Bits(True,False,False,False,False,False,False)


def source_candidate()->Flags:
    return Bits(False,False,True,False,False,False,False)


def source_items(hints:List[Candidate],current:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool])->List[Maybe[Nat]]:
    return object_rows(select(hints,current,owner,full,marked).rows)


def pair_member_tracked(w:World,k:Layout,m:Memory,own:Fn[Nat,Flags],b:Nat,o:Nat,i:Nat,items:List[Maybe[Nat]],
        pairs:Pairs[w,k,m,own,b,o,i,items],q:Nat,here:Eq[listed(q,items),True])->Eq[k.tracked(q),True]:
    match items,pairs:
        case Nil(),NoPair():return impossible(here)
        case Cons(Nothing(),rest),Stale(_,_,_,_,_,_,more):
            return pair_member_tracked(w,k,m,own,b,o,suc(i),rest,more,q,here)
        case Cons(Just(u),rest),Pair_(tracked,_,_,_,_,_,more):
            match or_cases(q==u,listed(q,rest),here):
                case Inl(same):return trans(cong(k.tracked,nat_eq_true(q,u,same)),tracked)
                case Inr(later):return pair_member_tracked(w,k,m,own,b,o,suc(i),rest,more,q,later)


class SubsetReady[k:Layout,m:Memory,items:List[Maybe[Nat]],refs:Fn[Nat,List[Nat]],others:List[Edge],total:Fn[Nat,Nat],
        flags:Fn[Nat,Flags],roots:Fn[Nat,Bool],out:Out[Unit]](Data):pass


@dataclass(frozen=True)
class Ready[k:Layout,m:Memory,items:List[Maybe[Nat]],refs:Fn[Nat,List[Nat]],others:List[Edge],total:Fn[Nat,Nat],
        flags:Fn[Nat,Flags],roots:Fn[Nat,Bool],out:Out[Unit]](SubsetReady[k,m,items,refs,others,total,flags,roots,out]):
    verdict:Judged[k,m,lambda q:listed(q,items),graph(refs,items,others),total,
        lambda q:held_flag(flags(q)),roots,lambda q:finalizer_ran(flags(q)),lambda q:turned(Subset(),flags(q)),out]
    unique:Once(items)
    picked_unique:Once(as_batch(picked(tests(Subset()),verdict.g,total,items)))
    picked_exact:Pi[Nat,lambda q:Eq[listed(q,as_batch(picked(tests(Subset()),verdict.g,total,items))),
        listed(q,items) and not seen(verdict.g(q))]]


def finish_subset_verdict(k:Layout,m:Memory,items:List[Maybe[Nat]],refs:Fn[Nat,List[Nat]],others:List[Edge],
        total:Fn[Nat,Nat],flags:Fn[Nat,Flags],roots:Fn[Nat,Bool],out:Out[Unit],
        verdict:Judged[k,m,lambda q:listed(q,items),graph(refs,items,others),total,
            lambda q:held_flag(flags(q)),roots,lambda q:finalizer_ran(flags(q)),lambda q:turned(Subset(),flags(q)),out],
        unique:Once(items),
        fresh:Pi[Nat,lambda q:Fn[Eq[listed(q,items),True],Eq[flags(q),source_candidate()]]])->SubsetReady[
        k,m,items,refs,others,total,flags,roots,out]:
    us=picked(tests(Subset()),verdict.g,total,items)
    return Ready(verdict,unique,selected_once(tests(Subset()),verdict.g,total,items,unique),
        lambda q:trans(batch_among(us,q),selected_are_reclaimed(Subset(),flags,verdict.g,total,items,graph(refs,items,others),
            lambda q:held_flag(flags(q)),roots,lambda q:lambda here:rewrite(fresh(q)(here),Refl()),verdict.words,verdict.done,q)))


def actual_subset_mark(w:World,k:Layout,m:Memory,hints:List[Candidate],current:Fn[Nat,Maybe[Nat]],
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
        fresh:Pi[Nat,lambda q:Fn[Eq[listed(q,source_items(hints,current,owner,full,marked)),True],
            Eq[flags(q),source_candidate()]]],
        rooted:Rooted[setting(Subset(),w,k,m,refs,total,flags,active_subset(),left,every,source_items(hints,current,owner,full,marked)),m,own,roots],
        enough:Eq[room(k,active_subset(),flags_after(Subset(),flags,source_items(hints,current,owner,full,marked)),every)
            +(length(source_items(hints,current,owner,full,marked))+effort(roots))<spare+suc(length(source_items(hints,current,owner,full,marked))),True])->SubsetReady[
        k,m,source_items(hints,current,owner,full,marked),refs,exterior(lambda q:listed(q,source_items(hints,current,owner,full,marked)),external),
        total,flags,lambda q:is_root(roots,own,q),recompute_reachability(spare+suc(length(source_items(hints,current,owner,full,marked))),w,m)]:
    items=source_items(hints,current,owner,full,marked)
    batch:Fn[Nat,Bool]=lambda q:listed(q,items)
    others=exterior(batch,external)
    verdict=subset_marks(spare+suc(length(items)),w,k,m,refs,total,flags,active_subset(),left,every,others,
        b,o,items,spare,own,roots,index,Refl(),pairs,number,records,details,scratch,
        lambda q:exterior_no_internal(batch,external,q),reads,members,clear,top,
        lambda q:lambda here:pair_member_tracked(w,k,m,own,b,o,0,items,records,q,here),
        lambda q:lambda here:rewrite(fresh(q)(here),Refl()),rooted,Refl(),enough)
    return finish_subset_verdict(k,m,items,refs,others,total,flags,lambda q:is_root(roots,own,q),
        recompute_reachability(spare+suc(length(items)),w,m),verdict,subset_objects_once(hints,current,owner,full,marked),fresh)
