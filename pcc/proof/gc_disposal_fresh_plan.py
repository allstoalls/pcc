"""Derive the quiet-path plan from physical candidate rows.

Fresh selection has no holes and no duplicate objects. The candidate
row and physical owner words supply Spread. The prefix set is computed
from actually selected members; freshness follows from uniqueness.
Closing each directly disposed object's slots is a physical witness.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,suc,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,Both,Inl,Inr,cong,sym,trans
from pcc.proof.arithmetic import nat_eq_refl,band_right,not_true
from pcc.proof.collector_refinement import look,differ,true_is_false,or_right,bor_left,both_false
from pcc.proof.collector_ground import Parted,Apart
from pcc.proof.collector_hold import Spread,SpreadEnd,SpreadObject,index_of
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_plan import Job,Plan,PlanEnd,PlanLeft,PlanFreed,Laid,Lays,Closing
from pcc.proof.collector_select import unmarked,Row,RowEnd,RowNode
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_yard import joins
from pcc.proof.materialized_census import as_batch
from pcc.proof.memory import At,Flags,Link


def planned_final(j:Job,off:Fn[Nat,Bool],items:List[Maybe[Nat]])->Fn[Nat,Bool]:
    match items:
        case Nil():return off
        case Cons(Nothing(),rest):return planned_final(j,off,rest)
        case Cons(Just(u),rest):return planned_final(j,joins(off,u) if j.freed(u) else off,rest)


def distinct(k:Fn[Nat,Bool],u:Nat,a:Nat,yes:Eq[k(u),True],no:Eq[k(a),False])->Eq[u==a,False]:
    return differ(u,a,lambda same:true_is_false(k(a),trans(sym(cong(k,same)),yes),no))


def absent_suffix(off:Fn[Nat,Bool],u:Nat,rest:List[Maybe[Nat]],
        excludes:Pi[Nat,lambda v:Fn[Eq[listed(v,Cons(Just(u),rest)),True],Eq[off(v),False]]],
        unique:Eq[listed(u,rest),False],v:Nat,there:Eq[listed(v,rest),True])->Eq[joins(off,u)(v),False]:
    return both_false(off(v),v==u,excludes(v)(or_right(v==u,listed(v,rest),there)),
        distinct(lambda x:listed(x,rest),v,u,there,unique))


def listed_head(u:Nat,rest:List[Nat])->Eq[listed(u,as_batch(Cons(u,rest))),True]:
    return bor_left(u==u,listed(u,as_batch(rest)),nat_eq_refl(u))


def row_spread(j:Job,i:Nat,us:List[Nat],row:Row[j.s.k,j.s.base,j.desk,j.start,i,us],
        known:Pi[Nat,lambda u:Fn[Eq[listed(u,as_batch(us)),True],Eq[j.s.k.tracked(u),True]]],
        owners:Pi[Nat,lambda u:Fn[Eq[listed(u,as_batch(us)),True],Eq[j.s.base.heap(j.s.k.node(u))(0),Link(At(u,0))]]])->Spread[
            j.s,j.desk,j.start,i,as_batch(us)]:
    match us,row:
        case Nil(),RowEnd():return SpreadEnd()
        case Cons(u,rest),RowNode(word,more):
            present=listed_head(u,rest)
            return SpreadObject(known(u)(present),word,owners(u)(present),
                row_spread(j,suc(i),rest,more,
                    lambda v:lambda there:known(v)(or_right(v==u,listed(v,as_batch(rest)),there)),
                    lambda v:lambda there:owners(v)(or_right(v==u,listed(v,as_batch(rest)),there))))


def row_laid(j:Job,g:Fn[Nat,Flags],i:Nat,u:Nat,apart:Parted[j.s],
        known:Eq[j.s.k.tracked(u),True],
        word:Eq[j.s.base.heap(j.desk)(j.start+i*8),Link(At(j.s.k.node(u),0))],
        owner:Eq[j.s.base.heap(j.s.k.node(u))(0),Link(At(u,0))],
        choice:Eq[unmarked(g(u)) and not deferred_kind(j.kind(u)),j.freed(u)],
        desk_node:Eq[j.s.k.is_node(j.desk),False],bag_node:Eq[j.s.k.is_node(j.bag),False],
        desk_thing:Eq[j.s.thing(j.desk),False],bag_thing:Eq[j.s.thing(j.bag),False])->Laid[j,g,i,u]:
    match apart:
        case Apart(_,things,nodes,_,_):
            node=index_of(j.s,apart,u,known)
            thing=things(u)(known)
            return Lays(known,word,owner,choice,nodes(j.s.k.node(u))(node),
                both_false(j.s.k.node(u)==j.desk,j.s.k.node(u)==j.bag,
                    distinct(j.s.k.is_node,j.s.k.node(u),j.desk,node,desk_node),
                    distinct(j.s.k.is_node,j.s.k.node(u),j.bag,node,bag_node)),
                thing,both_false(u==j.desk,u==j.bag,
                    distinct(j.s.thing,u,j.desk,thing,desk_thing),distinct(j.s.thing,u,j.bag,thing,bag_thing)))


def plan_fresh(j:Job,g:Fn[Nat,Flags],off:Fn[Nat,Bool],i:Nat,us:List[Nat],apart:Parted[j.s],
        spread:Spread[j.s,j.desk,j.start,i,as_batch(us)],unique:Once(as_batch(us)),
        excludes:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[off(v),False]]],
        choice:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[unmarked(g(v)) and not deferred_kind(j.kind(v)),j.freed(v)]]],
        closing:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[j.freed(v),True],
            Closing[j,v,j.s.w.slots_of(At(v,0)),j.bases(v)]]],
        desk_node:Eq[j.s.k.is_node(j.desk),False],bag_node:Eq[j.s.k.is_node(j.bag),False],
        desk_thing:Eq[j.s.thing(j.desk),False],bag_thing:Eq[j.s.thing(j.bag),False])->Plan[
            j,g,off,i,as_batch(us),planned_final(j,off,as_batch(us))]:
    match us,spread:
        case Nil(),SpreadEnd():return PlanEnd()
        case Cons(u,rest),SpreadObject(known,word,owner,more):
            match unique:
                case Both(not_again,once):
                    present=listed_head(u,rest)
                    fresh=excludes(u)(present)
                    row=row_laid(j,g,i,u,apart,known,word,owner,choice(u)(present),desk_node,bag_node,desk_thing,bag_thing)
                    match look(j.freed(u)):
                        case Inl(goes):
                            direct=not_true(deferred_kind(j.kind(u)),band_right(unmarked(g(u)),not deferred_kind(j.kind(u)),
                                trans(choice(u)(present),goes)))
                            return rewrite(goes,PlanFreed(row,goes,direct,fresh,closing(u)(present)(goes),
                                plan_fresh(j,g,joins(off,u),suc(i),rest,apart,more,once,
                                    lambda v:lambda there:absent_suffix(off,u,as_batch(rest),excludes,not_again,v,there),
                                    lambda v:lambda there:choice(v)(or_right(v==u,listed(v,as_batch(rest)),there)),
                                    lambda v:lambda there:lambda yes:closing(v)(or_right(v==u,listed(v,as_batch(rest)),there))(yes),
                                    desk_node,bag_node,desk_thing,bag_thing)))
                        case Inr(stays):
                            return rewrite(stays,PlanLeft(row,stays,fresh,
                                plan_fresh(j,g,off,suc(i),rest,apart,more,once,
                                    lambda v:lambda there:excludes(v)(or_right(v==u,listed(v,as_batch(rest)),there)),
                                    lambda v:lambda there:choice(v)(or_right(v==u,listed(v,as_batch(rest)),there)),
                                    lambda v:lambda there:lambda yes:closing(v)(or_right(v==u,listed(v,as_batch(rest)),there))(yes),
                                    desk_node,bag_node,desk_thing,bag_thing)))
