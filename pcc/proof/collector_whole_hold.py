"""Derive selected-row ownership from the actual whole mark and selection.

This discharges the per-row owner premise of selection_held. The initial
line names the actual live objects; neither the whole mark nor the
selection array writes may change those owner words.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, nat_eq_refl, nat_eq_true, zero_add
from pcc.proof.collection import Edge, First, Later, Member
from pcc.proof.collector_batch import Whole, held_flag, length, turned
from pcc.proof.collector_disposal_source import collect_flag, collect_hold, collect_select_loop2
from pcc.proof.collector_ground import Ground, Kept, Parted, Site, touched, node_is_node
from pcc.proof.collector_hold import Answered, Answers, armed, asked, held, over, raised
from pcc.proof.collector_quiet_disposal import quiet_items
from pcc.proof.collector_selection_hold import flag_hold_source, selection_held
from pcc.proof.collector_recheck import Judged, finalizer_ran
from pcc.proof.collector_refinement import Indexed, Layout, and_false, node_low, look, step, true_is_false
from pcc.proof.collector_select import Picked, picked, size
from pcc.proof.collector_selection import among, keeps, picked_are, tests
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_walk import Line, LineEnd, LineNode
from pcc.proof.memory import At, Done, Flags, Link, Memory, Out, Ptr, World, bind
from pcc.proof.prelude import And, Both, Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Int, Nat, Pi, impossible, linear, nonneg, rewrite, suc


def among_member(q: Nat,us: List[Nat],member: Member[q,us]) -> Eq[among(q,us),True]:
    match us,member:
        case Cons(q,rest),First():
            return rewrite(nat_eq_refl(q),Refl())
        case Cons(u,rest),Later(more):
            match look(q==u):
                case Inl(here):
                    return rewrite(here,Refl())
                case Inr(other):
                    return rewrite(other,among_member(q,rest,more))


def picked_member(g: Fn[Nat,Flags],total: Fn[Nat,Nat],items: List[Maybe[Nat]],q: Nat,
        member: Member[q,picked(tests(Whole()),g,total,items)]) -> Eq[listed(q,items),True]:
    return band_left(listed(q,items),keeps(tests(Whole()),g,total,q),trans(
        sym(picked_are(tests(Whole()),g,total,items,q)),among_member(q,picked(tests(Whole()),g,total,items),member)))


def line_owner(w: World,k: Layout,m: Memory,refs: Fn[Nat,List[Nat]],total: Fn[Nat,Nat],p: Ptr,
        items: List[Maybe[Nat]],line: Line[w,k,m,refs,total,p,items],q: Nat,
        here: Eq[listed(q,items),True]) -> And[
        Eq[k.tracked(q),True],Eq[m.heap(k.node(q))(0),Link(At(q,0))]]:
    match items,line:
        case Nil(),LineEnd():
            return impossible(here)
        case Cons(Just(u),rest),LineNode(known,owner,_,_,_,next,_,more):
            match look(q==u):
                case Inl(same):
                    match nat_eq_true(q,u,same):
                        case Refl():
                            return Both(known,owner)
                case Inr(other):
                    listed_rest: Eq[listed(q,items),listed(q,rest)]=rewrite(other,Refl())
                    return line_owner(w,k,m,refs,total,next,rest,more,q,trans(sym(listed_rest),here))


def node_array_apart(w:World,k:Layout,index:Indexed[w,k],u:Nat,array:Nat,known:Eq[k.tracked(u),True],
        nonnode:Eq[k.is_node(array),False])->Eq[k.node(u)==array,False]:
    match look(k.node(u)==array):
        case Inr(apart):
            return apart
        case Inl(same):
            named:Eq[k.is_node(array),True]=trans(sym(cong(k.is_node,nat_eq_true(k.node(u),array,same))),
                node_is_node(index,u,known))
            return absurd(true_is_false(k.is_node(array),named,nonnode))


def picked_owner(w: World,k: Layout,m: Memory,refs: Fn[Nat,List[Nat]],total: Fn[Nat,Nat],p: Ptr,
        items: List[Maybe[Nat]],line: Line[w,k,m,refs,total,p,items],index: Indexed[w,k],
        edges: List[Edge],flags: Fn[Nat,Flags],roots: Fn[Nat,Bool],fuel: Nat,
        verdict: Judged[k,m,lambda q:listed(q,items),edges,total,lambda q:held_flag(flags(q)),roots,
            lambda q:finalizer_ran(flags(q)),lambda q:turned(Whole(),flags(q)),recompute_reachability(fuel,w,m)],
        array: Nat,base: Nat,select_fuel: Nat,
        chosen: Picked[k,verdict.after,array,base,0,picked(tests(Whole()),verdict.g,total,items),
            collect_select_loop2(select_fuel,w,verdict.after,At(array,base),nonneg(0),p)],
        top: Eq[k.limit,m.next],nonnode: Eq[k.is_node(array),False],q: Nat,
        member: Member[q,picked(tests(Whole()),verdict.g,total,items)]) -> And[
        Eq[k.tracked(q),True],Eq[chosen.after.heap(k.node(q))(0),Link(At(q,0))]]:
    match line_owner(w,k,m,refs,total,p,items,line,q,picked_member(verdict.g,total,items,q,member)):
        case Both(known,owner):
            low=node_low(k,index,q,known)
            within: Eq[k.node(q)<m.next,True]=linear(low,top)
            apart=node_array_apart(w,k,index,q,array,known,nonnode)
            return Both(known,trans(chosen.elsewhere(k.node(q))(0)(apart),
                trans(verdict.kept_(k.node(q))(0)(within)(and_false(k.is_node(k.node(q)))),owner)))

def row_ground(w: World,k: Layout,thing: Fn[Nat,Bool],m: Memory) -> Ground:
    return Site(w,k,thing,lambda b:lambda o:False,m)


def same_size(us: List[Nat]) -> Eq[size(us),length(quiet_items(us))]:
    match us:
        case Nil():
            return Refl()
        case Cons(u,rest):
            return cong(lambda n:suc(n),same_size(rest))


def select_then_hold(w: World,m: Memory,p: Ptr,array: Nat,base: Nat,select_fuel: Nat,hold_fuel: Nat) -> Out[Int]:
    return bind(collect_select_loop2(select_fuel,w,m,At(array,base),nonneg(0),p),lambda middle:lambda n:
        bind(collect_flag(hold_fuel,w,middle,n,At(array,base)),lambda next:lambda _:
            collect_hold(hold_fuel,w,next,n,At(array,base))))


def selected_held(w: World,k: Layout,m: Memory,refs: Fn[Nat,List[Nat]],total: Fn[Nat,Nat],p: Ptr,
        items: List[Maybe[Nat]],line: Line[w,k,m,refs,total,p,items],index: Indexed[w,k],
        edges: List[Edge],flags: Fn[Nat,Flags],roots: Fn[Nat,Bool],fuel: Nat,
        verdict: Judged[k,m,lambda q:listed(q,items),edges,total,lambda q:held_flag(flags(q)),roots,
            lambda q:finalizer_ran(flags(q)),lambda q:turned(Whole(),flags(q)),recompute_reachability(fuel,w,m)],
        array: Nat,base: Nat,select_fuel: Nat,spare: Nat,
        chosen: Picked[k,verdict.after,array,base,0,picked(tests(Whole()),verdict.g,total,items),
            collect_select_loop2(select_fuel,w,verdict.after,At(array,base),nonneg(0),p)],
        top: Eq[k.limit,m.next],nonnode: Eq[k.is_node(array),False],thing: Fn[Nat,Bool],
        apart: Parted[row_ground(w,k,thing,chosen.after)],
        desk: Pi[Nat,lambda o:Eq[touched(row_ground(w,k,thing,chosen.after),array,o),False]],
        kept: Kept[row_ground(w,k,thing,chosen.after),verdict.g,total,chosen.after]) -> Answered[
        row_ground(w,k,thing,chosen.after),
        over(lambda f:held(f),over(lambda f:armed(f),verdict.g,quiet_items(picked(tests(Whole()),verdict.g,total,items))),
            quiet_items(picked(tests(Whole()),verdict.g,total,items))),
        raised(total,quiet_items(picked(tests(Whole()),verdict.g,total,items))),
        asked(w,nonneg(0),quiet_items(picked(tests(Whole()),verdict.g,total,items))),
        select_then_hold(w,verdict.after,p,array,base,select_fuel,
            spare+suc(length(quiet_items(picked(tests(Whole()),verdict.g,total,items))))) ]:
    us=picked(tests(Whole()),verdict.g,total,items)
    s=row_ground(w,k,thing,chosen.after)
    exact: Eq[0+size(us),length(quiet_items(us))]=trans(zero_add(size(us)),same_size(us))
    match selection_held(s,verdict.g,total,array,base,us,spare,chosen.row,
        lambda q:lambda member:picked_owner(w,k,m,refs,total,p,items,line,index,edges,flags,roots,fuel,verdict,
            array,base,select_fuel,chosen,top,nonnode,q,member).left,
        lambda q:lambda member:picked_owner(w,k,m,refs,total,p,items,line,index,edges,flags,roots,fuel,verdict,
            array,base,select_fuel,chosen,top,nonnode,q,member).right,
        apart,desk,kept):
        case Answers(end,held_end,kept_):
            first: Eq[collect_select_loop2(select_fuel,w,verdict.after,At(array,base),nonneg(0),p),
                Done(chosen.after,nonneg(length(quiet_items(us))))]=trans(chosen.ended,
                    cong(lambda n:Done(chosen.after,nonneg(n)),exact))
            return Answers(end,step(first,held_end),kept_)
