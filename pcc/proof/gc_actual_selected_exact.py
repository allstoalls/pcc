"""The freshly materialized physical selection has the exact unmarked set.

The source's flag and positive-count test already accounts for pending
zero-count terminal owners: the mark proof marks them. Thus the actual
picked row is exactly the unmarked census, including the proof that no
object occurs twice. No separate selected_exact predicate is supplied.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq,Refl,List,Maybe,And,Both,trans,cong
from pcc.proof.memory import Memory,Flags,Out
from pcc.proof.prelude import Unit
from pcc.proof.collection import Edge,reclaimed
from pcc.proof.collector_batch import Whole,held_flag,turned
from pcc.proof.collector_progress import seen
from pcc.proof.collector_recheck import Judged,finalizer_ran
from pcc.proof.collector_refinement import Layout,no_flags
from pcc.proof.collector_selection import tests,selected_are_reclaimed
from pcc.proof.collector_select import picked
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.materialized_census import View,Materialized,empty,as_batch
from pcc.proof.gc_materialized_batch_once import fresh_candidate_once,batch_among


def actual_picked_exact(k:Layout,m:Memory,v:View,rows:list[Nat],limit:Nat,
        materialized:Materialized[empty(),rows,limit,v],
        edges:List[Edge],counts:Fn[Nat,Nat],roots:Fn[Nat,Bool],out:Out[Unit],
        verdict:Judged[k,m,lambda q:listed(q,as_batch(v.items)),edges,counts,
            lambda q:held_flag(no_flags()),roots,lambda q:finalizer_ran(no_flags()),lambda q:turned(Whole(),no_flags()),out])->And[
        Once(as_batch(picked(tests(Whole()),verdict.g,counts,as_batch(v.items)))),
        Pi[Nat,lambda q:Eq[listed(q,as_batch(picked(tests(Whole()),verdict.g,counts,as_batch(v.items)))),
            listed(q,as_batch(v.items)) and not seen(verdict.g(q))]]]:
    batch=as_batch(v.items)
    us=picked(tests(Whole()),verdict.g,counts,batch)
    return Both(fresh_candidate_once(rows,limit,v,materialized,tests(Whole()),verdict.g,counts),
        lambda q:trans(batch_among(us,q),selected_are_reclaimed(Whole(),lambda _:no_flags(),verdict.g,counts,batch,edges,
            lambda q:held_flag(no_flags()),roots,lambda _:lambda _:Refl(),verdict.words,verdict.done,q)))
