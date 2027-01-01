"""Retain the same actual mark result when the physical graph is regrouped.

The materialized census may enumerate all objects in one order, while
the disposal snapshot groups the selected owners before exterior edges.
Mark safety depends on the incoming internal multiplicity and on edge
membership, not on the list order. The physical mark image is unchanged.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq,Refl,List,cong,trans,sym
from pcc.proof.memory import Memory,Flags,Out
from pcc.proof.prelude import Unit
from pcc.proof.collector_refinement import Layout
from pcc.proof.collection import Edge,Ref,Member,inside,kept
from pcc.proof.candidate_revalidation import retain
from pcc.proof.collector_safety import Marked,Marks
from pcc.proof.collector_recheck import Judged,Judge
from pcc.proof.collector_progress import seen


def same_seed(batch:Fn[Nat,Bool],old:List[Edge],new:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],
        roots:Fn[Nat,Bool],finalized:Fn[Nat,Bool],q:Nat,
        internal:Eq[inside(batch,old,q),inside(batch,new,q)])->Eq[
        kept(batch,old,counts,held,roots,finalized,q),kept(batch,new,counts,held,roots,finalized,q)]:
    return cong(lambda n:retain(batch(q),counts(q),n,held(q),roots(q),finalized(q)),internal)


def regroup_marks(batch:Fn[Nat,Bool],old:List[Edge],new:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],
        roots:Fn[Nat,Bool],finalized:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        prior:Marked[batch,old,counts,held,roots,finalized,marked],
        internal:Pi[Nat,lambda q:Eq[inside(batch,old,q),inside(batch,new,q)]],
        inclusion:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),new],Member[Ref(u,v),old]]]])->Marked[
        batch,new,counts,held,roots,finalized,marked]:
    match prior:
        case Marks(seeds,spreads):
            return Marks(lambda q:lambda in_batch:lambda seed:seeds(q)(in_batch)(
                trans(same_seed(batch,old,new,counts,held,roots,finalized,q,internal(q)),seed)),
                lambda u:lambda v:lambda edge:lambda from_batch:lambda to_batch:lambda already:
                spreads(u)(v)(inclusion(u)(v)(edge))(from_batch)(to_batch)(already))


def regroup_judged(k:Layout,initial:Memory,batch:Fn[Nat,Bool],old:List[Edge],new:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],
        roots:Fn[Nat,Bool],finalized:Fn[Nat,Bool],base:Fn[Nat,Flags],out:Out[Unit],
        prior:Judged[k,initial,batch,old,counts,held,roots,finalized,base,out],
        internal:Pi[Nat,lambda q:Eq[inside(batch,old,q),inside(batch,new,q)]],
        inclusion:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[Ref(u,v),new],Member[Ref(u,v),old]]]])->Judged[
        k,initial,batch,new,counts,held,roots,finalized,base,out]:
    match prior:
        case Judge(m,g,ended,kept_,states,words,names,done):
            return Judge(m,g,ended,kept_,states,words,names,
                regroup_marks(batch,old,new,counts,held,roots,finalized,lambda q:seen(g(q)),done,internal,inclusion))
