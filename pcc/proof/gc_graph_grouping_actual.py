"""The selected disposal graph is a regrouping of the physical full graph.

Every selected source is present exactly once, and its physical slot
sequence is the source's group in the full census graph. The resulting
graph is the selected groups followed by the untouched exterior. The
incoming internal multiplicities and edge membership therefore match the
source mark verdict regardless of the enumeration order.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,Inl,Inr,cong,trans,sym,subst,absurd
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.collection import Edge,Ref,Member,inside
from pcc.proof.collector_refinement import look,bor_left,or_right,true_is_false
from pcc.proof.collector_clear import head_false,rest_false
from pcc.proof.collector_settle import Once,turn_around
from pcc.proof.collector_verdict import join,from_object,graph,listed,or_other
from pcc.proof.gc_list_storage_identity import nat_eq_refl_after
from pcc.proof.gc_disposal_derived_contracts import exterior
from pcc.proof.gc_graph_regroup import pick,regroup,regroup_inside,regroup_member


def empty_exterior(edges:List[Edge])->Eq[exterior(lambda _:False,edges),edges]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(s,t),rest):return cong(lambda xs:Cons(Ref(s,t),xs),empty_exterior(rest))


def exterior_tail(u:Nat,rest:List[Maybe[Nat]],edges:List[Edge])->Eq[
        exterior(lambda s:listed(s,Cons(Just(u),rest)),edges),
        exterior(lambda s:listed(s,rest),exterior(lambda s:s==u,edges))]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(s,t),tail):
            exact=exterior_tail(u,rest,tail)
            match look(s==u):
                case Inl(same):return rewrite(same,exact)
                case Inr(other):
                    match look(listed(s,rest)):
                        case Inl(yes):return rewrite(other,rewrite(yes,exact))
                        case Inr(no):return rewrite(other,rewrite(no,cong(lambda xs:Cons(Ref(s,t),xs),exact)))


def not_same_sources(s:Nat,u:Nat,v:Nat,su:Eq[s==u,True],sv:Eq[s==v,True],apart:Eq[v==u,False])->Eq[False,True]:
    equality=trans(sym(nat_eq_true(s,v,sv)),nat_eq_true(s,u,su))
    return absurd(true_is_false(v==u,nat_eq_refl_after(v,u,equality),apart))


def pick_other_kept(u:Nat,v:Nat,edges:List[Edge],apart:Eq[v==u,False])->Eq[
        pick(lambda s:s==v,exterior(lambda s:s==u,edges)),pick(lambda s:s==v,edges)]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(s,t),tail):
            exact=pick_other_kept(u,v,tail,apart)
            match look(s==u),look(s==v):
                case Inl(su),Inl(sv):
                    bad=not_same_sources(s,u,v,su,sv,apart)
                    return impossible(bad)
                case Inl(su),Inr(sv):return rewrite(su,rewrite(sv,exact))
                case Inr(su),Inl(sv):return rewrite(su,rewrite(sv,cong(lambda xs:Cons(Ref(s,t),xs),exact)))
                case Inr(su),Inr(sv):return rewrite(su,rewrite(sv,exact))


def selected_apart(u:Nat,v:Nat,rest:List[Maybe[Nat]],no:Eq[listed(u,rest),False],here:Eq[listed(v,rest),True])->Eq[v==u,False]:
    match look(v==u):
        case Inr(apart):return apart
        case Inl(same):
            found=trans(sym(cong(lambda q:listed(q,rest),nat_eq_true(v,u,same))),here)
            return absurd(true_is_false(listed(u,rest),found,no))


def regroup_actual(refs:Fn[Nat,List[Nat]],items:List[Maybe[Nat]],edges:List[Edge],unique:Once(items),
        groups:Pi[Nat,lambda u:Fn[Eq[listed(u,items),True],Eq[pick(lambda s:s==u,edges),from_object(u,refs(u))]]])->Eq[
        regroup(items,edges),graph(refs,items,exterior(lambda s:listed(s,items),edges))]:
    match items:
        case Nil():return sym(empty_exterior(edges))
        case Cons(Nothing(),rest):return regroup_actual(refs,rest,edges,unique,groups)
        case Cons(Just(u),rest):
            tail=exterior(lambda s:s==u,edges)
            own=groups(u)(bor_left(u==u,listed(u,rest),nat_eq_refl(u)))
            tail_groups:Pi[Nat,lambda v:Fn[Eq[listed(v,rest),True],
                Eq[pick(lambda s:s==v,tail),from_object(v,refs(v))]]]=lambda v:lambda here:trans(
                    pick_other_kept(u,v,edges,selected_apart(u,v,rest,unique.left,here)),
                    groups(v)(or_right(v==u,listed(v,rest),here)))
            grouped=regroup_actual(refs,rest,tail,unique.right,tail_groups)
            return trans(cong(lambda first:join(first,regroup(rest,tail)),own),trans(
                cong(lambda more:join(from_object(u,refs(u)),more),grouped),
                cong(lambda ext:join(from_object(u,refs(u)),graph(refs,rest,ext)),sym(exterior_tail(u,rest,edges)))))


def pick_join(v:Nat,a:List[Edge],b:List[Edge])->Eq[
        pick(lambda s:s==v,join(a,b)),join(pick(lambda s:s==v,a),pick(lambda s:s==v,b))]:
    match a:
        case Nil():return Refl()
        case Cons(Ref(s,t),rest):
            more=pick_join(v,rest,b)
            match look(s==v):
                case Inl(yes):return rewrite(yes,cong(lambda xs:Cons(Ref(s,t),xs),more))
                case Inr(no):return rewrite(no,more)


def pick_own(v:Nat,u:Nat,refs:List[Nat],same:Eq[u==v,True])->Eq[
        pick(lambda s:s==v,from_object(u,refs)),from_object(u,refs)]:
    match refs:
        case Nil():return Refl()
        case Cons(t,rest):return rewrite(same,cong(lambda xs:Cons(Ref(u,t),xs),pick_own(v,u,rest,same)))


def pick_not_own(v:Nat,u:Nat,refs:List[Nat],other:Eq[u==v,False])->Eq[
        pick(lambda s:s==v,from_object(u,refs)),Nil[Edge]()]:
    match refs:
        case Nil():return Refl()
        case Cons(_,rest):return rewrite(other,pick_not_own(v,u,rest,other))


def pick_absent_graph(v:Nat,refs:Fn[Nat,List[Nat]],items:List[Maybe[Nat]],others:List[Edge],
        absent:Eq[listed(v,items),False])->Eq[
        pick(lambda s:s==v,graph(refs,items,others)),pick(lambda s:s==v,others)]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return pick_absent_graph(v,refs,rest,others,absent)
        case Cons(Just(u),rest):
            other=head_false(v==u,listed(v,rest),absent)
            backward:Eq[u==v,False]=trans(turn_around(u,v),other)
            exact=pick_not_own(v,u,refs(u),backward)
            return trans(pick_join(v,from_object(u,refs(u)),graph(refs,rest,others)),
                trans(cong(lambda xs:join(xs,pick(lambda s:s==v,graph(refs,rest,others))),exact),
                    pick_absent_graph(v,refs,rest,others,rest_false(v==u,listed(v,rest),absent))))


def join_empty(edges:List[Edge])->Eq[join(edges,Nil()),edges]:
    match edges:
        case Nil():return Refl()
        case Cons(e,rest):return cong(lambda xs:Cons(e,xs),join_empty(rest))


def pick_from_full(v:Nat,refs:Fn[Nat,List[Nat]],items:List[Maybe[Nat]],others:List[Edge],unique:Once(items),
        here:Eq[listed(v,items),True],outside:Eq[pick(lambda s:s==v,others),Nil[Edge]()])->Eq[
        pick(lambda s:s==v,graph(refs,items,others)),from_object(v,refs(v))]:
    match items:
        case Nil():return impossible(here)
        case Cons(Nothing(),rest):return pick_from_full(v,refs,rest,others,unique,here,outside)
        case Cons(Just(u),rest):
            start=pick_join(v,from_object(u,refs(u)),graph(refs,rest,others))
            match look(v==u):
                case Inr(other):
                    absent=pick_not_own(v,u,refs(u),trans(turn_around(u,v),other))
                    return trans(start,trans(cong(lambda xs:join(xs,pick(lambda s:s==v,graph(refs,rest,others))),absent),
                        pick_from_full(v,refs,rest,others,unique.right,or_other(v==u,listed(v,rest),here,other),outside)))
                case Inl(same):
                    eq=nat_eq_true(v,u,same)
                    own=pick_own(v,u,refs(u),trans(turn_around(u,v),same))
                    no=trans(cong(lambda q:listed(q,rest),eq),unique.left)
                    tail=trans(pick_absent_graph(v,refs,rest,others,no),outside)
                    return trans(start,trans(cong(lambda xs:join(xs,pick(lambda s:s==v,graph(refs,rest,others))),own),trans(
                        cong(lambda xs:join(from_object(u,refs(u)),xs),tail),trans(join_empty(from_object(u,refs(u))),
                            cong(lambda q:from_object(q,refs(q)),sym(eq))))))


def exterior_excludes(v:Nat,batch:Fn[Nat,Bool],edges:List[Edge],here:Eq[batch(v),True])->Eq[
        pick(lambda s:s==v,exterior(batch,edges)),Nil[Edge]()]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(s,t),rest):
            match look(batch(s)):
                case Inl(yes):return rewrite(yes,exterior_excludes(v,batch,rest,here))
                case Inr(no):
                    match look(s==v):
                        case Inl(same):
                            impossible_hit=trans(cong(batch,nat_eq_true(s,v,same)),here)
                            return absurd(true_is_false(batch(s),impossible_hit,no))
                        case Inr(other):return rewrite(no,rewrite(other,exterior_excludes(v,batch,rest,here)))


def actual_group_counts(refs:Fn[Nat,List[Nat]],items:List[Maybe[Nat]],edges:List[Edge],unique:Once(items),
        groups:Pi[Nat,lambda u:Fn[Eq[listed(u,items),True],Eq[pick(lambda s:s==u,edges),from_object(u,refs(u))]]],
        batch:Fn[Nat,Bool],v:Nat)->Eq[
        inside(batch,graph(refs,items,exterior(lambda s:listed(s,items),edges)),v),inside(batch,edges,v)]:
    return trans(cong(lambda xs:inside(batch,xs,v),sym(regroup_actual(refs,items,edges,unique,groups))),
        regroup_inside(batch,items,edges,v))


def actual_group_members(refs:Fn[Nat,List[Nat]],items:List[Maybe[Nat]],edges:List[Edge],unique:Once(items),
        groups:Pi[Nat,lambda u:Fn[Eq[listed(u,items),True],Eq[pick(lambda s:s==u,edges),from_object(u,refs(u))]]],
        e:Edge,member:Member[e,graph(refs,items,exterior(lambda s:listed(s,items),edges))])->Member[e,edges]:
    return regroup_member(items,edges,e,subst(lambda xs:Member[e,xs],sym(regroup_actual(refs,items,edges,unique,groups)),member))
