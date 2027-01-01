"""Derive disposal Once from actual fresh materialization and node selection.

Materialized is the source-bound successful full census. The initial
view is empty; a duplicate census row preserves the old roster, and a
fresh insertion requires tracked=False. The existing collector selection
theorem writes precisely picked into the physical candidate array.
Consequently this premise of Prepared is derived for a complete same-view
whole-heap selection, not assumed for each materialized roster.
"""
from __future__ import annotations

from pcc.proof.runtime import Nat, Bool, Fn, rewrite
from pcc.proof.prelude import Eq, Refl, List, Cons, Nil, Maybe, Just, Nothing, Both, Inl, Inr, cong, sym, trans, subst
from pcc.proof.memory import Flags
from pcc.proof.materialized_census import (View, Valid, Materialized, Complete, Duplicate, Added,
    as_batch, lists, tracked, empty, empty_valid, insert_new, new_valid)
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_settle import Once
from pcc.proof.collector_select import picked
from pcc.proof.collector_selection import among, keeps, picked_are
from pcc.proof.collector_refinement import look, branch, otherwise

def batch_members(items:List[Nat],q:Nat)->Eq[listed(q,as_batch(items)),lists(q,items)]:
    match items:
        case Nil(): return Refl()
        case Cons(u,rest): return cong(lambda b:q==u or b,batch_members(rest,q))

def batch_among(items:List[Nat],q:Nat)->Eq[listed(q,as_batch(items)),among(q,items)]:
    match items:
        case Nil(): return Refl()
        case Cons(u,rest): return cong(lambda b:q==u or b,batch_among(rest,q))

def materialized_once(v:View,rows:list[Nat],limit:Nat,result:View,good:Valid[v,limit],
        once:Once(as_batch(v.items)),run:Materialized[v,rows,limit,result])->Once(as_batch(result.items)):
    match rows,run:
        case [],Complete(): return once
        case [obj,*rest],Duplicate(_,more):
            return materialized_once(v,rest,limit,result,good,once,more)
        case [obj,*rest],Added(node,absent,obj_live,node_live,vacant,inside,no_obj,no_node,apart,more):
            no:Eq[listed(obj,as_batch(v.items)),False]=trans(batch_members(v.items,obj),trans(sym(good.exact(obj)),absent))
            return materialized_once(insert_new(v,obj,node),rest,limit,result,
                new_valid(v,limit,obj,node,good,obj_live,node_live,vacant,inside,absent,no_obj,no_node,apart),
                Both(no,once),more)

def fresh_once(rows:list[Nat],limit:Nat,result:View,run:Materialized[empty(),rows,limit,result])->Once(as_batch(result.items)):
    return materialized_once(empty(),rows,limit,result,empty_valid(limit),Refl(),run)

def not_picked(test:Fn[Flags,Bool],g:Fn[Nat,Flags],total:Fn[Nat,Nat],items:List[Maybe[Nat]],q:Nat,
        no:Eq[listed(q,items),False])->Eq[listed(q,as_batch(picked(test,g,total,items))),False]:
    return trans(batch_among(picked(test,g,total,items),q),
        trans(picked_are(test,g,total,items,q),cong(lambda b:b and keeps(test,g,total,q),no)))

def selected_once(test:Fn[Flags,Bool],g:Fn[Nat,Flags],total:Fn[Nat,Nat],items:List[Maybe[Nat]],
        once:Once(items))->Once(as_batch(picked(test,g,total,items))):
    match items:
        case Nil(): return Refl()
        case Cons(Nothing(),rest): return selected_once(test,g,total,rest,once)
        case Cons(Just(u),rest):
            match look(keeps(test,g,total,u)):
                case Inl(yes):
                    same:Eq[picked(test,g,total,items),Cons(u,picked(test,g,total,rest))]=branch(yes,Refl())
                    return subst(lambda us:Once(as_batch(us)),sym(same),
                        Both(not_picked(test,g,total,rest,u,once.left),selected_once(test,g,total,rest,once.right)))
                case Inr(no):
                    same:Eq[picked(test,g,total,items),picked(test,g,total,rest)]=otherwise(no,Refl())
                    return subst(lambda us:Once(as_batch(us)),sym(same),selected_once(test,g,total,rest,once.right))

def fresh_candidate_once(rows:list[Nat],limit:Nat,result:View,run:Materialized[empty(),rows,limit,result],
        test:Fn[Flags,Bool],g:Fn[Nat,Flags],total:Fn[Nat,Nat])->Once(as_batch(picked(test,g,total,as_batch(result.items)))):
    return selected_once(test,g,total,as_batch(result.items),fresh_once(rows,limit,result,run))


from pcc.proof.collector_quiet_disposal import quiet_items
from pcc.proof.collector_dispose import Deal
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_select import Picked
from pcc.proof.memory import Memory, Out
from pcc.proof.runtime import Int
from pcc.proof.prelude import And


def quiet_batch_eq(us:List[Nat])->Eq[as_batch(us),quiet_items(us)]:
    match us:
        case Nil(): return Refl()
        case Cons(u,rest): return cong(lambda rows:Cons(Just(u),rows),quiet_batch_eq(rest))


def selected_preparation_once(d:Deal,rows:list[Nat],limit:Nat,result:View,
        run:Materialized[empty(),rows,limit,result],test:Fn[Flags,Bool],g:Fn[Nat,Flags],total:Fn[Nat,Nat],
        initial:Memory,out:Out[Int],
        chosen:Picked[d.j.s.k,initial,d.j.desk,d.j.start,0,picked(test,g,total,as_batch(result.items)),out],
        same_items:Eq[d.items,quiet_items(picked(test,g,total,as_batch(result.items)))])->And[
            Picked[d.j.s.k,initial,d.j.desk,d.j.start,0,picked(test,g,total,as_batch(result.items)),out],Once(d.items)]:
    picked_items=picked(test,g,total,as_batch(result.items))
    same:Eq[as_batch(picked_items),d.items]=trans(quiet_batch_eq(picked_items),sym(same_items))
    return Both(chosen,subst(lambda items:Once(items),same,
        fresh_candidate_once(rows,limit,result,run,test,g,total)))
