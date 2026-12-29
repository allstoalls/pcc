"""Compose the stopped-world census with the collector's actual Layout/Index.

The full fresh-view branch inserts each enumerated object, preserving an
existing node on duplicate input. A successful allocation supplies a fresh
node. The proof below constructs exact roster membership, inverse lookup
and bounds inductively, instead of supplying the collector a prevalidated
Layout and Index. The per-call actual memory correspondence is explicit:
the real pool/index operations must witness the projected insertion.
"""
from __future__ import annotations

from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, impossible, rewrite
from pcc.proof.prelude import Eq, Refl, Inl, Inr, List, Nil, Cons, Just, Maybe, Both, And, trans, sym, cong, absurd
from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collector_refinement import Layout, Nodes, Indexed, Index, Clear, Reads, true_is_false
from pcc.proof.collector_marking import Knows, Known
from pcc.proof.collector_worklist import Setting
from pcc.proof.collection import Member, First, Later
from pcc.proof.memory import World, At, Ptr, Null, Cell
from pcc.proof.loops import known


class View(Data):
    pass


@dataclass(frozen=True)
class Roster(View):
    forward: Fn[Nat, Nat]
    inverse: Fn[Nat, Nat]
    items: List[Nat]


def empty() -> View:
    return Roster(lambda _: 0, lambda _: 0, Nil())


def set_word(words: Fn[Nat, Nat], key: Nat, value: Nat) -> Fn[Nat, Nat]:
    return lambda q: value if q == key else words(q)


def insert_new(v: View, obj: Nat, node: Nat) -> View:
    return Roster(set_word(v.forward, obj, node), set_word(v.inverse, node, obj), Cons(obj, v.items))


def tracked(v: View, obj: Nat) -> Bool:
    return not (v.forward(obj) == 0)


def is_node(v: View, node: Nat) -> Bool:
    return not (v.inverse(node) == 0)


def lists(v: Nat, items: List[Nat]) -> Bool:
    match items:
        case Nil():
            return False
        case Cons(x, rest):
            return v == x or lists(v, rest)


def candidates(v: Nat, rows: list[Nat]) -> Bool:
    match rows:
        case []:
            return False
        case [x, *rest]:
            return v == x or candidates(v, rest)


class Valid[v: View, limit: Nat](Data):
    pass


@dataclass(frozen=True)
class Registry[v: View, limit: Nat](Valid[v, limit]):
    null_obj: Eq[v.forward(0), 0]
    null_node: Eq[v.inverse(0), 0]
    inverse_of: Pi[Nat, lambda q: Fn[Eq[tracked(v,q),True], Eq[v.inverse(v.forward(q)),q]]]
    forward_of: Pi[Nat, lambda n: Fn[Eq[is_node(v,n),True], Eq[v.forward(v.inverse(n)),n]]]
    disjoint: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[is_node(v,q),False]]]
    bound: Pi[Nat, lambda n: Fn[Eq[is_node(v,n),True],Eq[n<limit,True]]]
    exact: Pi[Nat, lambda q: Eq[tracked(v,q),lists(q,v.items)]]


def empty_valid(limit: Nat) -> Valid[empty(),limit]:
    return Registry(Refl(),Refl(),
        lambda q:lambda live:absurd(true_is_false(False,live,Refl())),
        lambda n:lambda live:absurd(true_is_false(False,live,Refl())),
        lambda q:lambda live:absurd(true_is_false(False,live,Refl())),
        lambda n:lambda live:absurd(true_is_false(False,live,Refl())),
        lambda q:Refl())


def at_key(words: Fn[Nat,Nat], key: Nat, value: Nat) -> Eq[set_word(words,key,value)(key),value]:
    return rewrite(nat_eq_refl(key),Refl())


def not_null(x: Nat, yes: Eq[not (x==0),True]) -> Eq[x==0,False]:
    match x==0:
        case True:
            return impossible(yes)
        case False:
            return Refl()


def nonzero(x: Nat, no: Eq[x==0,False]) -> Eq[not (x==0),True]:
    match x==0:
        case True:
            return impossible(no)
        case False:
            return Refl()


def unequal_zero(x: Nat, zero: Eq[0==x,True], no: Eq[x==0,False]) -> Eq[0==x,False]:
    return absurd(true_is_false(x==0,cong(lambda n:n==0,sym(nat_eq_true(0,x,zero))),no))


def zero_apart(x: Nat, no: Eq[x==0,False]) -> Eq[0==x,False]:
    match known(0==x):
        case Inl(z):
            return unequal_zero(x,z,no)
        case Inr(apart):
            return apart


def retained_not_new(v: View, q: Nat, obj: Nat, node: Nat,
        inv: Eq[v.inverse(v.forward(q)),q], vacant: Eq[v.inverse(node),0],
        q_live: Eq[tracked(v,q),True], zero: Eq[v.forward(0),0]) -> Eq[v.forward(q)==node,False]:
    match known(v.forward(q)==node):
        case Inr(apart):
            return apart
        case Inl(same):
            qzero: Eq[q,0] = trans(sym(inv),trans(cong(v.inverse,nat_eq_true(v.forward(q),node,same)),vacant))
            dead: Eq[tracked(v,q),False] = trans(cong(lambda x:tracked(v,x),qzero),rewrite(zero,Refl()))
            return absurd(true_is_false(tracked(v,q),q_live,dead))


def inverse_after(v: View, obj: Nat, node: Nat, q: Nat,
        vacant: Eq[v.inverse(node),0], zero: Eq[v.forward(0),0],
        old: Pi[Nat,lambda x:Fn[Eq[tracked(v,x),True],Eq[v.inverse(v.forward(x)),x]]],
        live: Eq[tracked(insert_new(v,obj,node),q),True]) -> Eq[
        insert_new(v,obj,node).inverse(insert_new(v,obj,node).forward(q)),q]:
    match known(q==obj):
        case Inl(same):
            return rewrite(same,rewrite(nat_eq_refl(node),sym(nat_eq_true(q,obj,same))))
        case Inr(apart):
            same_live: Eq[tracked(insert_new(v,obj,node),q),tracked(v,q)] = rewrite(apart,Refl())
            old_live: Eq[tracked(v,q),True] = trans(sym(same_live),live)
            old_inv = old(q)(old_live)
            different = retained_not_new(v,q,obj,node,old_inv,vacant,old_live,zero)
            return rewrite(apart,rewrite(different,old_inv))


def bound_after(v: View,obj: Nat,node: Nat,limit: Nat,q: Nat,inside: Eq[node<limit,True],
        old: Pi[Nat,lambda n:Fn[Eq[is_node(v,n),True],Eq[n<limit,True]]],
        live: Eq[is_node(insert_new(v,obj,node),q),True]) -> Eq[q<limit,True]:
    match known(q==node):
        case Inl(same):
            return rewrite(nat_eq_true(q,node,same),inside)
        case Inr(apart):
            same_live: Eq[is_node(insert_new(v,obj,node),q),is_node(v,q)] = rewrite(apart,Refl())
            return old(q)(trans(sym(same_live),live))


def listed_after(v: View,obj: Nat,node: Nat,q: Nat,
        node_live: Eq[node==0,False],old: Eq[tracked(v,q),lists(q,v.items)]) -> Eq[
        tracked(insert_new(v,obj,node),q),lists(q,insert_new(v,obj,node).items)]:
    match known(q==obj):
        case Inl(same):
            return rewrite(same,rewrite(node_live,Refl()))
        case Inr(apart):
            return rewrite(apart,old)


def swapped(v: View) -> View:
    return Roster(v.inverse,v.forward,Nil())


def vacant_object(v: View,obj: Nat,absent: Eq[tracked(v,obj),False]) -> Eq[v.forward(obj),0]:
    match known(v.forward(obj)==0):
        case Inl(yes):
            return nat_eq_true(v.forward(obj),0,yes)
        case Inr(no):
            return absurd(true_is_false(tracked(v,obj),nonzero(v.forward(obj),no),absent))


def forward_after(v: View,obj: Nat,node: Nat,q: Nat,absent: Eq[tracked(v,obj),False],
        zero_node: Eq[v.inverse(0),0],
        old: Pi[Nat,lambda n:Fn[Eq[is_node(v,n),True],Eq[v.forward(v.inverse(n)),n]]],
        live: Eq[is_node(insert_new(v,obj,node),q),True]) -> Eq[
        insert_new(v,obj,node).forward(insert_new(v,obj,node).inverse(q)),q]:
    return inverse_after(swapped(v),node,obj,q,vacant_object(v,obj,absent),zero_node,old,live)


def disjoint_after(v: View,obj: Nat,node: Nat,q: Nat,
        node_not_obj: Eq[tracked(v,node),False],obj_not_node: Eq[is_node(v,obj),False],
        apart: Eq[obj==node,False],
        old: Pi[Nat,lambda x:Fn[Eq[tracked(v,x),True],Eq[is_node(v,x),False]]],
        live: Eq[tracked(insert_new(v,obj,node),q),True]) -> Eq[is_node(insert_new(v,obj,node),q),False]:
    match known(q==obj):
        case Inl(here):
            return rewrite(nat_eq_true(q,obj,here),rewrite(apart,obj_not_node))
        case Inr(other):
            before: Eq[tracked(insert_new(v,obj,node),q),tracked(v,q)] = rewrite(other,Refl())
            was=trans(sym(before),live)
            match known(q==node):
                case Inl(same):
                    equal=nat_eq_true(q,node,same)
                    return absurd(true_is_false(tracked(v,q),was,trans(cong(lambda x:tracked(v,x),equal),node_not_obj)))
                case Inr(no):
                    return rewrite(no,old(q)(was))


def new_valid(v: View,limit: Nat,obj: Nat,node: Nat,
        good: Valid[v,limit], obj_live: Eq[obj==0,False],node_live: Eq[node==0,False],
        vacant: Eq[v.inverse(node),0],inside: Eq[node<limit,True],absent: Eq[tracked(v,obj),False],
        node_not_obj: Eq[tracked(v,node),False],obj_not_node: Eq[is_node(v,obj),False],
        apart: Eq[obj==node,False]) -> Valid[insert_new(v,obj,node),limit]:
    match good:
        case Registry(zero,zero_node,inv,back,disjoint,bound,exact):
            return Registry(rewrite(zero_apart(obj,obj_live),zero),
                rewrite(zero_apart(node,node_live),zero_node),
                lambda q:lambda live:inverse_after(v,obj,node,q,vacant,zero,inv,live),
                lambda q:lambda live:forward_after(v,obj,node,q,absent,zero_node,back,live),
                lambda q:lambda live:disjoint_after(v,obj,node,q,node_not_obj,obj_not_node,apart,disjoint,live),
                lambda q:lambda live:bound_after(v,obj,node,limit,q,inside,bound,live),
                lambda q:listed_after(v,obj,node,q,node_live,exact(q)))


class Materialized[v: View, rows: list[Nat], limit: Nat, result: View](Data):
    """Projection of a successful full count/fill loop with each node result."""
    pass


@dataclass(frozen=True)
class Complete[v: View,limit: Nat](Materialized[v,[],limit,v]):
    pass


@dataclass(frozen=True)
class Duplicate[v: View,obj: Nat,rest: list[Nat],limit: Nat,result: View](
        Materialized[v,[obj,*rest],limit,result]):
    found: Eq[tracked(v,obj),True]
    more: Materialized[v,rest,limit,result]


@dataclass(frozen=True)
class Added[v: View,obj: Nat,rest: list[Nat],limit: Nat,result: View](
        Materialized[v,[obj,*rest],limit,result]):
    node: Nat
    absent: Eq[tracked(v,obj),False]
    obj_live: Eq[obj==0,False]
    node_live: Eq[node==0,False]
    vacant: Eq[v.inverse(node),0]
    inside: Eq[node<limit,True]
    node_not_obj: Eq[tracked(v,node),False]
    obj_not_node: Eq[is_node(v,obj),False]
    apart: Eq[obj==node,False]
    more: Materialized[insert_new(v,obj,node),rest,limit,result]


def materialized_valid(v: View, rows: list[Nat], limit: Nat, result: View,
        good: Valid[v,limit], run: Materialized[v,rows,limit,result]) -> Valid[result,limit]:
    match rows,run:
        case [],Complete():
            return good
        case [obj,*rest],Duplicate(_,more):
            return materialized_valid(v,rest,limit,result,good,more)
        case [obj,*rest],Added(node,absent,obj_live,node_live,vacant,inside,no_obj,no_node,apart,more):
            return materialized_valid(insert_new(v,obj,node),rest,limit,result,
                new_valid(v,limit,obj,node,good,obj_live,node_live,vacant,inside,absent,no_obj,no_node,apart),more)


def layout(v: View,limit: Nat,words: Fn[Nat,Cell]) -> Layout:
    return Nodes(lambda q:tracked(v,q),v.forward,lambda n:is_node(v,n),limit,words)


def node_address(v: View,obj: Nat) -> Ptr:
    return At(v.forward(obj),0) if tracked(v,obj) else Null()


def tracked_nonzero(v: View,q: Nat,zero: Eq[v.forward(0),0],live: Eq[tracked(v,q),True]) -> Eq[q==0,False]:
    match known(q==0):
        case Inr(no):
            return no
        case Inl(yes):
            dead: Eq[tracked(v,q),False] = trans(cong(lambda x:tracked(v,x),nat_eq_true(q,0,yes)),rewrite(zero,Refl()))
            return absurd(true_is_false(tracked(v,q),live,dead))


def index_from_materialization(w: World,v: View,limit: Nat,words: Fn[Nat,Cell],
        valid: Valid[v,limit],lookup: Pi[Nat,lambda q:Eq[w.node_of(At(q,0)),node_address(v,q)]]) -> Indexed[w,layout(v,limit,words)]:
    match valid:
        case Registry(zero,_,inverse,_,_,bound,_):
            return Index(
                lambda q:lambda live:trans(lookup(q),rewrite(live,Refl())),
                lambda q:lambda dead:trans(lookup(q),rewrite(dead,Refl())),
                lambda q:lambda live:rewrite(inverse(q)(live),nonzero(q,tracked_nonzero(v,q,zero,live))),
                lambda u:lambda q:lambda a:lambda b:lambda same:trans(
                    sym(inverse(u)(a)),trans(cong(v.inverse,same),inverse(q)(b))),
                bound)


def member_of(q: Nat, items: List[Nat], yes: Eq[lists(q,items),True]) -> Member[q,items]:
    match items:
        case Nil():
            return impossible(yes)
        case Cons(x,rest):
            match known(q==x):
                case Inl(same):
                    match nat_eq_true(q,x,same):
                        case Refl():
                            return First()
                case Inr(other):
                    same: Eq[lists(q,items),lists(q,rest)] = rewrite(other,Refl())
                    return Later(member_of(q,rest,trans(sym(same),yes)))


def roster_member(v: View,limit: Nat,good: Valid[v,limit],q: Nat,live: Eq[tracked(v,q),True]) -> Member[q,v.items]:
    match good:
        case Registry(_,_,_,_,_,_,exact):
            return member_of(q,v.items,trans(sym(exact(q)),live))


def or_associates(a: Bool,b: Bool,c: Bool) -> Eq[(a or b) or c,a or (b or c)]:
    match a:
        case True:
            return Refl()
        case False:
            return Refl()


def or_false_value(a: Bool) -> Eq[a,a or False]:
    match a:
        case True:
            return Refl()
        case False:
            return Refl()


def or_true_value(a: Bool) -> Eq[True,a or True]:
    match a:
        case True:
            return Refl()
        case False:
            return Refl()


def inserted_membership(v: View,obj: Nat,node: Nat,q: Nat,live: Eq[node==0,False]) -> Eq[
        tracked(insert_new(v,obj,node),q),tracked(v,q) or q==obj]:
    match known(q==obj):
        case Inr(apart):
            return rewrite(apart,or_false_value(tracked(v,q)))
        case Inl(same):
            return rewrite(same,rewrite(live,or_true_value(tracked(v,q))))


def duplicate_membership(v: View,obj: Nat,q: Nat,hit: Eq[tracked(v,obj),True]) -> Eq[
        tracked(v,q),tracked(v,q) or q==obj]:
    match known(q==obj):
        case Inr(apart):
            return rewrite(apart,or_false_value(tracked(v,q)))
        case Inl(same):
            actual: Eq[tracked(v,q),True] = trans(cong(lambda u:tracked(v,u),nat_eq_true(q,obj,same)),hit)
            return rewrite(same,rewrite(actual,Refl()))


def census_membership(v: View,rows: list[Nat],limit: Nat,result: View,
        run: Materialized[v,rows,limit,result],q: Nat) -> Eq[
        tracked(result,q),tracked(v,q) or candidates(q,rows)]:
    match rows,run:
        case [],Complete():
            return or_false_value(tracked(v,q))
        case [obj,*rest],Duplicate(hit,more):
            return trans(census_membership(v,rest,limit,result,more,q),trans(
                cong(lambda b:b or candidates(q,rest),duplicate_membership(v,obj,q,hit)),
                or_associates(tracked(v,q),q==obj,candidates(q,rest))))
        case [obj,*rest],Added(node,_,_,live,_,_,_,_,_,more):
            return trans(census_membership(insert_new(v,obj,node),rest,limit,result,more,q),trans(
                cong(lambda b:b or candidates(q,rest),inserted_membership(v,obj,node,q,live)),
                or_associates(tracked(v,q),q==obj,candidates(q,rest))))


# The two count/fill streams supply exactly this successful materialization.
from pcc.proof.materialized_census_source import whole_input, added_count
from pcc.proof.object_census import full_count_fill
from pcc.proof.lists import append, kept
from pcc.proof.memory import Memory, Flags, Count, Link, State
from pcc.proof.runtime import Int, nonneg
from pcc.proof.collector_worklist import Fixed
from pcc.proof.collector_walk import Line, LineEnd, LineNode
from pcc.proof.collector_root_model import many
from pcc.proof.prelude import cong2


def full_input_exact(small: list[Nat],sm: Fn[Nat,Bool],large: list[Nat],lm: Fn[Nat,Bool]) -> Eq[
        whole_input(small,sm,large,lm),append(kept(small,sm),kept(large,lm))]:
    return cong2(lambda a:lambda b:append(a,b),full_count_fill(small,sm),full_count_fill(large,lm))


def fresh_census(small: list[Nat],sm: Fn[Nat,Bool],large: list[Nat],lm: Fn[Nat,Bool],
        limit: Nat,result: View,run: Materialized[empty(),whole_input(small,sm,large,lm),limit,result]) -> And[
        Valid[result,limit],Pi[Nat,lambda q:Eq[tracked(result,q),candidates(q,append(kept(small,sm),kept(large,lm)))]]]:
    return Both(materialized_valid(empty(),whole_input(small,sm,large,lm),limit,result,empty_valid(limit),run),
        lambda q:trans(census_membership(empty(),whole_input(small,sm,large,lm),limit,result,run,q),
            cong(lambda rs:candidates(q,rs),full_input_exact(small,sm,large,lm))))


def step_codes(v: View,rows: list[Nat],limit: Nat,result: View,
        run: Materialized[v,rows,limit,result]) -> list[Bool]:
    match rows,run:
        case [],Complete():
            return []
        case [obj,*rest],Duplicate(_,more):
            return [False,*step_codes(v,rest,limit,result,more)]
        case [obj,*rest],Added(node,_,_,_,_,_,_,_,_,more):
            return [True,*step_codes(insert_new(v,obj,node),rest,limit,result,more)]


def full_count_is_nodes(v: View,rows: list[Nat],limit: Nat,result: View,
        run: Materialized[v,rows,limit,result]) -> Eq[
        added_count(step_codes(v,rows,limit,result,run),many(v.items)),many(result.items)]:
    match rows,run:
        case [],Complete():
            return Refl()
        case [obj,*rest],Duplicate(_,more):
            return full_count_is_nodes(v,rest,limit,result,more)
        case [obj,*rest],Added(node,_,_,_,_,_,_,_,_,more):
            return full_count_is_nodes(insert_new(v,obj,node),rest,limit,result,more)


def known_from_view(w: World,v: View,limit: Nat,words: Fn[Nat,Cell],good: Valid[v,limit],
        before: Memory,refs: Fn[Nat,List[Nat]],active: Flags,left: Fn[Nat,Int],desk: Nat,inline: Nat,
        lookup: Pi[Nat,lambda q:Eq[w.node_of(At(q,0)),node_address(v,q)]],
        reads: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Reads[layout(v,limit,words),before,w.slots_of(At(q,0)),refs(q)]]],
        clear: Clear(layout(v,limit,words),before)) -> Known[
        Fixed(w,layout(v,limit,words),active,refs,v.items,before,left,desk,inline)]:
    return Knows(index_from_materialization(w,v,limit,words,good,lookup),reads,
        lambda q:lambda live:roster_member(v,limit,good,q,live),clear)


def view_head(v: View,items: List[Nat]) -> Ptr:
    match items:
        case Nil():
            return Null()
        case Cons(q,_):
            return At(v.forward(q),0)


def as_batch(items: List[Nat]) -> List[Maybe[Nat]]:
    match items:
        case Nil():
            return Nil()
        case Cons(q,rest):
            return Cons(Just(q),as_batch(rest))


class Links[v: View,m: Memory,items: List[Nat]](Data):
    """Observed actual forward node links and owners in the held roster."""
    pass


@dataclass(frozen=True)
class LinkEnd[v: View,m: Memory](Links[v,m,Nil()]):
    pass


@dataclass(frozen=True)
class LinkHead[v: View,m: Memory,q: Nat,rest: List[Nat]](Links[v,m,Cons(q,rest)]):
    owner: Eq[m.heap(v.forward(q))(0),Link(At(q,0))]
    next: Eq[m.heap(v.forward(q))(32),Link(view_head(v,rest))]
    more: Links[v,m,rest]


def named_member(q: Nat,items: List[Nat],member: Member[q,items]) -> Eq[lists(q,items),True]:
    match items,member:
        case Cons(q,rest),First():
            return rewrite(nat_eq_refl(q),Refl())
        case Cons(x,rest),Later(more):
            match known(q==x):
                case Inl(here):
                    return rewrite(here,Refl())
                case Inr(elsewhere):
                    return rewrite(elsewhere,named_member(q,rest,more))


def line_from_links(w: World,v: View,limit: Nat,words: Fn[Nat,Cell],m: Memory,
        refs: Fn[Nat,List[Nat]],total: Fn[Nat,Nat],items: List[Nat],links: Links[v,m,items],
        members: Pi[Nat,lambda q:Fn[Member[q,items],Eq[tracked(v,q),True]]],
        plain: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[is_node(v,q),False]]],
        counts: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(q)(0),Count(nonneg(total(q)))]]],
        reads: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Reads[layout(v,limit,words),m,w.slots_of(At(q,0)),refs(q)]]]) -> Line[
        w,layout(v,limit,words),m,refs,total,view_head(v,items),as_batch(items)]:
    match items,links:
        case Nil(),LinkEnd():
            return LineEnd()
        case Cons(q,rest),LinkHead(owner,next,more):
            live=members(q)(First())
            return LineNode(live,owner,plain(q)(live),counts(q)(live),reads(q)(live),view_head(v,rest),next,
                line_from_links(w,v,limit,words,m,refs,total,rest,more,
                    lambda x:lambda member:members(x)(Later(member)),plain,counts,reads))


def full_view_line(w: World,v: View,limit: Nat,words: Fn[Nat,Cell],m: Memory,
        refs: Fn[Nat,List[Nat]],total: Fn[Nat,Nat],good: Valid[v,limit],links: Links[v,m,v.items],
        head: Eq[words(6),Link(view_head(v,v.items))],
        counts: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Eq[m.heap(q)(0),Count(nonneg(total(q)))]]],
        reads: Pi[Nat,lambda q:Fn[Eq[tracked(v,q),True],Reads[layout(v,limit,words),m,w.slots_of(At(q,0)),refs(q)]]]) -> And[
        Eq[layout(v,limit,words).words(6),Link(view_head(v,v.items))],
        Line[w,layout(v,limit,words),m,refs,total,view_head(v,v.items),as_batch(v.items)]]:
    match good:
        case Registry(_,_,_,_,plain,_,exact):
            return Both(head,line_from_links(w,v,limit,words,m,refs,total,v.items,links,
                lambda q:lambda member:trans(exact(q),named_member(q,v.items,member)),plain,counts,reads))
