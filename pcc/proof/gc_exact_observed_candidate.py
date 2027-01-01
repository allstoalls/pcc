"""The actual observed candidate row inherits the exact census verdict."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Int
from pcc.proof.prelude import Eq,List,Maybe,And,Both,Unit,subst,sym,trans
from pcc.proof.arithmetic import band_left
from pcc.proof.memory import Memory,World,Out,Flags
from pcc.proof.collection import Member,Edge
from pcc.proof.collector_refinement import Layout,Indexed
from pcc.proof.collector_batch import Whole
from pcc.proof.collector_progress import seen
from pcc.proof.collector_selection import tests
from pcc.proof.collector_select import Picked,picked
from pcc.proof.collector_whole_hold import among_member
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_settle import Once
from pcc.proof.materialized_census import View,as_batch
from pcc.proof.gc_materialized_batch_once import batch_among
from pcc.proof.gc_fresh_exact_disposal import ExactCensus
from pcc.proof.gc_candidate_row_identity import same_picked_objects


def exact_observed_row(w:World,k:Layout,m:Memory,v:View,refs:Fn[Nat,List[Nat]],ext:List[Edge],
        total:Fn[Nat,Nat],roots:Fn[Nat,Bool],marker:Out[Unit],
        proof:ExactCensus[k,m,v,refs,ext,total,roots,marker],
        array:Nat,base:Nat,i:Nat,us:List[Nat],out:Out[Int],
        observed:Picked[k,proof.original.after,array,base,i,us,out],
        actual:Picked[k,proof.original.after,array,base,i,
            picked(tests(Whole()),proof.original.g,total,as_batch(v.items)),out],
        index:Indexed[w,k],
        observed_known:Pi[Nat,lambda q:Fn[Member[q,us],Eq[k.tracked(q),True]]],
        census_known:Pi[Nat,lambda q:Fn[Eq[listed(q,as_batch(v.items)),True],Eq[k.tracked(q),True]]])->And[
        Once(as_batch(us)),
        Pi[Nat,lambda q:Eq[listed(q,as_batch(us)),listed(q,as_batch(v.items)) and not seen(proof.original.g(q))]]]:
    selected=picked(tests(Whole()),proof.original.g,total,as_batch(v.items))
    actual_known:Pi[Nat,lambda q:Fn[Member[q,selected],Eq[k.tracked(q),True]]]=lambda q:lambda here:census_known(q)(
        band_left(listed(q,as_batch(v.items)),not seen(proof.original.g(q)),trans(sym(proof.exact(q)),
            trans(batch_among(selected,q),among_member(q,selected,here)))))
    same=same_picked_objects(w,k,proof.original.after,array,base,i,us,selected,out,observed,actual,index,observed_known,actual_known)
    return Both(subst(lambda row:Once(as_batch(row)),sym(same),proof.unique),
        subst(lambda row:Pi[Nat,lambda q:Eq[listed(q,as_batch(row)),listed(q,as_batch(v.items)) and not seen(proof.original.g(q))]],
            sym(same),proof.exact))
