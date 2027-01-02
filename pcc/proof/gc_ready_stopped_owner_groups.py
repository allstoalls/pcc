"""The actual Ready clear visits retain their logical source-object groups.

An external list/dict/set field can live in a different raw allocation
from its owning object. The physical block/offset alone is not the
source of the graph edge. The accepted ListsDead witness names that
actual source object u; its Cuts roster supplies every physical visit.
Flattening reproduces the exact visit order, and the grouped counted
edge projection equals the actual doomed-owned graph (with duplicates).
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,Inl,Inr,trans,sym,cong
from pcc.proof.memory import At
from pcc.proof.collection import Edge
from pcc.proof.collector_verdict import graph,join,from_object,listed
from pcc.proof.collector_refinement import look
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_clear import Lists,ListsEnd,ListsNothing,ListsAlive,ListsDead
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_dispose import Deal,Ready,doomed,judged,nothing,first_listed,later_listed
from pcc.proof.gc_ready_stopped_visit_inventory import Visit,append_visits,visit_kids,cut_visits,cut_visits_kids,clear_visits,ready_clear_visits


class VisitGroup(Data):pass


@dataclass(frozen=True)
class OwnedGroup(VisitGroup):
    source:Nat
    visits:List[Visit]


def owner_groups(s:Ground,refs:Fn[Nat,List[Nat]],dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        rows:Lists[s,refs,dead,done,items,end])->List[VisitGroup]:
    match items,rows:
        case Nil(),ListsEnd():return Nil()
        case Cons(Nothing(),rest),ListsNothing(more):return owner_groups(s,refs,dead,done,rest,end,more)
        case Cons(Just(u),rest),ListsAlive(_,more):return owner_groups(s,refs,dead,done,rest,end,more)
        case Cons(Just(u),rest),ListsDead(_,middle,cuts,more):
            return Cons(OwnedGroup(u,cut_visits(s,done,s.w.slots_of(At(u,0)),refs(u),middle,cuts)),owner_groups(s,refs,dead,middle,rest,end,more))


def flatten_groups(groups:List[VisitGroup])->List[Visit]:
    match groups:
        case Nil():return Nil()
        case Cons(OwnedGroup(_,visits),tail):return append_visits(visits,flatten_groups(tail))


def grouped_edges(groups:List[VisitGroup])->List[Edge]:
    match groups:
        case Nil():return Nil()
        case Cons(OwnedGroup(u,visits),tail):return join(from_object(u,visit_kids(visits)),grouped_edges(tail))


def groups_flatten(s:Ground,refs:Fn[Nat,List[Nat]],dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        rows:Lists[s,refs,dead,done,items,end])->Eq[flatten_groups(owner_groups(s,refs,dead,done,items,end,rows)),clear_visits(s,refs,dead,done,items,end,rows)]:
    match items,rows:
        case Nil(),ListsEnd():return Refl()
        case Cons(Nothing(),rest),ListsNothing(more):return groups_flatten(s,refs,dead,done,rest,end,more)
        case Cons(Just(u),rest),ListsAlive(_,more):return groups_flatten(s,refs,dead,done,rest,end,more)
        case Cons(Just(u),rest),ListsDead(_,middle,cuts,more):return cong(lambda visits:append_visits(
            cut_visits(s,done,s.w.slots_of(At(u,0)),refs(u),middle,cuts),visits),groups_flatten(s,refs,dead,middle,rest,end,more))


def masked_graph(dead:Fn[Nat,Bool],refs:Fn[Nat,List[Nat]],items:List[Maybe[Nat]])->List[Edge]:
    return graph(lambda u:refs(u) if dead(u) else Nil(),items,Nil())


def groups_edges(s:Ground,refs:Fn[Nat,List[Nat]],dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        rows:Lists[s,refs,dead,done,items,end])->Eq[grouped_edges(owner_groups(s,refs,dead,done,items,end,rows)),masked_graph(dead,refs,items)]:
    match items,rows:
        case Nil(),ListsEnd():return Refl()
        case Cons(Nothing(),rest),ListsNothing(more):return groups_edges(s,refs,dead,done,rest,end,more)
        case Cons(Just(u),rest),ListsAlive(no,more):return rewrite(no,groups_edges(s,refs,dead,done,rest,end,more))
        case Cons(Just(u),rest),ListsDead(yes,middle,cuts,more):
            tail=grouped_edges(owner_groups(s,refs,dead,middle,rest,end,more))
            return rewrite(yes,trans(cong(lambda ks:join(from_object(u,ks),tail),cut_visits_kids(s,done,s.w.slots_of(At(u,0)),refs(u),middle,cuts)),
                cong(lambda edges:join(from_object(u,refs(u)),edges),groups_edges(s,refs,dead,middle,rest,end,more))))


def mask_graph_agree(a:Fn[Nat,Bool],b:Fn[Nat,Bool],refs:Fn[Nat,List[Nat]],items:List[Maybe[Nat]],
        same:Pi[Nat,lambda q:Fn[Eq[listed(q,items),True],Eq[a(q),b(q)]]])->Eq[masked_graph(a,refs,items),masked_graph(b,refs,items)]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return mask_graph_agree(a,b,refs,rest,same)
        case Cons(Just(u),rest):
            tail=mask_graph_agree(a,b,refs,rest,lambda q:lambda member:same(q)(later_listed(q,u,rest,member)))
            agreement=same(u)(first_listed(u,rest))
            match look(b(u)):
                case Inl(yes):return rewrite(trans(agreement,yes),rewrite(yes,cong(lambda edges:join(from_object(u,refs(u)),edges),tail)))
                case Inr(no):return rewrite(trans(agreement,no),rewrite(no,tail))


def ready_owner_groups(d:Deal,r:Ready[d])->List[VisitGroup]:
    return owner_groups(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists)


def ready_groups_flatten(d:Deal,r:Ready[d])->Eq[flatten_groups(ready_owner_groups(d,r)),ready_clear_visits(d,r)]:
    return groups_flatten(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists)


def ready_groups_edges(d:Deal,r:Ready[d])->Eq[grouped_edges(ready_owner_groups(d,r)),masked_graph(lambda v:doomed(d,v),d.owned,d.items)]:
    return trans(groups_edges(d.j.s,d.owned,lambda v:unmarked(d.g(v)),lambda b:lambda o:nothing(b,o),d.items,d.j.cleared,r.lists),
        mask_graph_agree(lambda v:unmarked(d.g(v)),lambda v:doomed(d,v),d.owned,d.items,lambda v:lambda member:judged(d,v,member)))
