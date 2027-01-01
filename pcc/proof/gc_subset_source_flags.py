"""Source subset insertion writes the exact candidate flag to each row.

The actual preparation stores _SUBSET_CANDIDATE (not a read/modify/write)
for every accepted row. Applying this write sequence to the observed node
words reconstructs the fresh subset flags. Later duplicate hints do not
change the result, and current-index identity connects object records
to those node writes.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Maybe,Just,Nil,Cons,Inl,Inr,trans,sym,cong
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.collection import or_cases
from pcc.proof.collector_refinement import look,bor_left,or_right
from pcc.proof.collector_verdict import listed
from pcc.proof.memory import Flags,Bits
from pcc.proof.subset_prepare_source import Candidate,select
from pcc.proof.gc_subset_prepare_unique import object_rows,node_rows,Current,CurrentEnd,CurrentRow,number,subset_current


def candidate_flags()->Flags:
    return Bits(False,False,True,False,False,False,False)


def set_candidate(initial:Fn[Nat,Flags],node:Nat)->Fn[Nat,Flags]:
    return lambda q:candidate_flags() if q==node else initial(q)


def written_flags(rows:List[Candidate],initial:Fn[Nat,Flags])->Fn[Nat,Flags]:
    match rows:
        case Nil():return initial
        case Cons(p,rest):return written_flags(rest,set_candidate(initial,p.node))


def stays_candidate(rows:List[Candidate],initial:Fn[Nat,Flags],node:Nat,
        before:Eq[initial(node),candidate_flags()])->Eq[written_flags(rows,initial)(node),candidate_flags()]:
    match rows:
        case Nil():return before
        case Cons(p,rest):
            match look(node==p.node):
                case Inl(same):return stays_candidate(rest,set_candidate(initial,p.node),node,rewrite(same,Refl()))
                case Inr(other):return stays_candidate(rest,set_candidate(initial,p.node),node,rewrite(other,before))


def written_candidate(rows:List[Candidate],initial:Fn[Nat,Flags],node:Nat,
        here:Eq[listed(node,node_rows(rows)),True])->Eq[written_flags(rows,initial)(node),candidate_flags()]:
    match rows:
        case Nil():return impossible(here)
        case Cons(p,rest):
            match or_cases(node==p.node,listed(node,node_rows(rest)),here):
                case Inl(same):return stays_candidate(rest,set_candidate(initial,p.node),node,rewrite(same,Refl()))
                case Inr(tail):return written_candidate(rest,set_candidate(initial,p.node),node,tail)


def unchanged_outside(rows:List[Candidate],initial:Fn[Nat,Flags],node:Nat,
        outside:Eq[listed(node,node_rows(rows)),False])->Eq[written_flags(rows,initial)(node),initial(node)]:
    match rows:
        case Nil():return Refl()
        case Cons(p,rest):
            match look(node==p.node):
                case Inl(same):
                    hit=bor_left(node==p.node,listed(node,node_rows(rest)),same)
                    bad:Eq[True,False]=trans(sym(hit),outside)
                    return impossible(bad)
                case Inr(other):
                    tail:Eq[listed(node,node_rows(rest)),False]=trans(sym(cong(lambda b:b or listed(node,node_rows(rest)),other)),outside)
                    return trans(unchanged_outside(rest,set_candidate(initial,p.node),node,tail),rewrite(other,Refl()))


def chosen_node_member(rows:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],full:Fn[Nat,Bool],
        current:Current[rows,index,owner,full],obj:Nat,node:Nat,lookup:Eq[index(obj),Just(node)],
        here:Eq[listed(obj,object_rows(rows)),True])->Eq[listed(node,node_rows(rows)),True]:
    match rows,current:
        case Nil(),CurrentEnd():return impossible(here)
        case Cons(p,rest),CurrentRow(indexed,_,_,more):
            match or_cases(obj==p.obj,listed(obj,object_rows(rest)),here):
                case Inl(same):
                    other=trans(sym(cong(index,nat_eq_true(obj,p.obj,same))),lookup)
                    nodes=cong(number,trans(sym(other),indexed))
                    same_node=trans(sym(cong(lambda u:node==u,nodes)),nat_eq_refl(node))
                    return bor_left(node==p.node,listed(node,node_rows(rest)),same_node)
                case Inr(tail):
                    return or_right(node==p.node,listed(node,node_rows(rest)),
                        chosen_node_member(rest,index,owner,full,more,obj,node,lookup,tail))


def source_selected_flags(hints:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool],initial:Fn[Nat,Flags],obj:Nat,node:Nat,
        lookup:Eq[index(obj),Just(node)],
        here:Eq[listed(obj,object_rows(select(hints,index,owner,full,marked).rows)),True])->Eq[
        written_flags(select(hints,index,owner,full,marked).rows,initial)(node),candidate_flags()]:
    rows=select(hints,index,owner,full,marked).rows
    return written_candidate(rows,initial,node,chosen_node_member(rows,index,owner,full,
        subset_current(hints,index,owner,full,marked),obj,node,lookup,here))
