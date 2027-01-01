"""The real subset preparation rejects stale and duplicate records.

The source's current index plus node owner test establishes the live
snapshot identity; the candidate bit set on insertion rejects subsequent
duplicates in either object or node identity. An address replacement may
be selected only as its current validated identity; historical address
hints never contribute old counts or references.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data,impossible,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,Nothing,Just,Nil,Cons,Both,Inl,Inr,trans,sym,cong,absurd
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl,band_left,band_right
from pcc.proof.collector_refinement import look,true_is_false,bor_left,or_right
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_settle import Once
from pcc.proof.subset_prepare_source import Candidate,Hint,Prepared,Selected,names,eligible,tagged,select


def object_rows(rows:List[Candidate])->List[Maybe[Nat]]:
    match rows:
        case Nil():return Nil()
        case Cons(p,rest):return Cons(Just(p.obj),object_rows(rest))


def node_rows(rows:List[Candidate])->List[Maybe[Nat]]:
    match rows:
        case Nil():return Nil()
        case Cons(p,rest):return Cons(Just(p.node),node_rows(rest))


def number(value:Maybe[Nat])->Nat:
    match value:
        case Nothing():return 0
        case Just(v):return v


def actual_name(value:Maybe[Nat],wanted:Nat,yes:Eq[names(value,wanted),True])->Eq[value,Just(wanted)]:
    match value:
        case Nothing():return impossible(yes)
        case Just(v):return cong(lambda q:Just(q),nat_eq_true(v,wanted,yes))


def selected_index(p:Candidate,index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],full:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        yes:Eq[eligible(p,index,owner,full,marked),True])->Eq[index(p.obj),Just(p.node)]:
    return actual_name(index(p.obj),p.node,band_left(names(index(p.obj),p.node),
        names(owner(p.node),p.obj) and not (marked(p.node) or full(p.node)),yes))


def selected_owner(p:Candidate,index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],full:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        yes:Eq[eligible(p,index,owner,full,marked),True])->Eq[owner(p.node),Just(p.obj)]:
    other=band_right(names(index(p.obj),p.node),names(owner(p.node),p.obj) and not (marked(p.node) or full(p.node)),yes)
    return actual_name(owner(p.node),p.obj,band_left(names(owner(p.node),p.obj),not (marked(p.node) or full(p.node)),other))


def selected_allowed(p:Candidate,index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],full:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        yes:Eq[eligible(p,index,owner,full,marked),True])->Eq[not (marked(p.node) or full(p.node)),True]:
    return band_right(names(owner(p.node),p.obj),not (marked(p.node) or full(p.node)),
        band_right(names(index(p.obj),p.node),names(owner(p.node),p.obj) and not (marked(p.node) or full(p.node)),yes))


def candidate_was_free(p:Candidate,index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],full:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        yes:Eq[eligible(p,index,owner,full,marked),True])->Eq[marked(p.node),False]:
    clean=selected_allowed(p,index,owner,full,marked,yes)
    match look(marked(p.node)):
        case Inr(no):return no
        case Inl(hit):
            bad=trans(sym(cong(lambda b:not (b or full(p.node)),hit)),clean)
            return impossible(bad)


def not_full_view(p:Candidate,index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],full:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        yes:Eq[eligible(p,index,owner,full,marked),True])->Eq[full(p.node),False]:
    clean=selected_allowed(p,index,owner,full,marked,yes)
    match look(full(p.node)):
        case Inr(no):return no
        case Inl(hit):
            empty=candidate_was_free(p,index,owner,full,marked,yes)
            clear_full=trans(sym(cong(lambda b:not (b or full(p.node)),empty)),clean)
            bad=trans(sym(cong(lambda b:not b,hit)),clear_full)
            return impossible(bad)


def marked_node_excluded(hints:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool],key:Nat,already:Eq[marked(key),True])->Eq[
        listed(key,node_rows(select(hints,index,owner,full,marked).rows)),False]:
    match hints:
        case Nil():return Refl()
        case Cons(p,rest):
            match look(eligible(p,index,owner,full,marked)):
                case Inr(no):return rewrite(no,marked_node_excluded(rest,index,owner,full,marked,key,already))
                case Inl(yes):
                    match look(key==p.node):
                        case Inl(same):
                            here=trans(sym(cong(marked,nat_eq_true(key,p.node,same))),already)
                            return absurd(true_is_false(marked(p.node),here,candidate_was_free(p,index,owner,full,marked,yes)))
                        case Inr(other):
                            tail=marked_node_excluded(rest,index,owner,full,tagged(marked,p.node),key,
                                or_right(p.node==key,marked(key),already))
                            return rewrite(yes,rewrite(other,tail))


def marked_object_excluded(hints:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool],obj:Nat,key:Nat,lookup:Eq[index(obj),Just(key)],already:Eq[marked(key),True])->Eq[
        listed(obj,object_rows(select(hints,index,owner,full,marked).rows)),False]:
    match hints:
        case Nil():return Refl()
        case Cons(p,rest):
            match look(eligible(p,index,owner,full,marked)):
                case Inr(no):return rewrite(no,marked_object_excluded(rest,index,owner,full,marked,obj,key,lookup,already))
                case Inl(yes):
                    match look(obj==p.obj):
                        case Inl(same):
                            into=trans(sym(cong(index,nat_eq_true(obj,p.obj,same))),lookup)
                            same_node=cong(number,trans(sym(selected_index(p,index,owner,full,marked,yes)),into))
                            here=trans(cong(marked,same_node),already)
                            return absurd(true_is_false(marked(p.node),here,candidate_was_free(p,index,owner,full,marked,yes)))
                        case Inr(other):
                            tail=marked_object_excluded(rest,index,owner,full,tagged(marked,p.node),obj,key,lookup,
                                or_right(p.node==key,marked(key),already))
                            return rewrite(yes,rewrite(other,tail))


def subset_nodes_once(hints:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool])->Once(node_rows(select(hints,index,owner,full,marked).rows)):
    match hints:
        case Nil():return Refl()
        case Cons(p,rest):
            match look(eligible(p,index,owner,full,marked)):
                case Inr(no):return rewrite(no,subset_nodes_once(rest,index,owner,full,marked))
                case Inl(yes):
                    updated=tagged(marked,p.node)
                    absent=marked_node_excluded(rest,index,owner,full,updated,p.node,
                        bor_left(p.node==p.node,marked(p.node),nat_eq_refl(p.node)))
                    return rewrite(yes,Both(absent,subset_nodes_once(rest,index,owner,full,updated)))


def subset_objects_once(hints:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool])->Once(object_rows(select(hints,index,owner,full,marked).rows)):
    match hints:
        case Nil():return Refl()
        case Cons(p,rest):
            match look(eligible(p,index,owner,full,marked)):
                case Inr(no):return rewrite(no,subset_objects_once(rest,index,owner,full,marked))
                case Inl(yes):
                    updated=tagged(marked,p.node)
                    absent=marked_object_excluded(rest,index,owner,full,updated,p.obj,p.node,
                        selected_index(p,index,owner,full,marked,yes),
                        bor_left(p.node==p.node,marked(p.node),nat_eq_refl(p.node)))
                    return rewrite(yes,Both(absent,subset_objects_once(rest,index,owner,full,updated)))


class Current[rows:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],full:Fn[Nat,Bool]](Data):pass


@dataclass(frozen=True)
class CurrentEnd[index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],full:Fn[Nat,Bool]](
        Current[Nil(),index,owner,full]):pass


@dataclass(frozen=True)
class CurrentRow[p:Candidate,rest:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],full:Fn[Nat,Bool]](
        Current[Cons(p,rest),index,owner,full]):
    indexed:Eq[index(p.obj),Just(p.node)]
    owns:Eq[owner(p.node),Just(p.obj)]
    not_full:Eq[full(p.node),False]
    more:Current[rest,index,owner,full]


def subset_current(hints:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool])->Current[select(hints,index,owner,full,marked).rows,index,owner,full]:
    match hints:
        case Nil():return CurrentEnd()
        case Cons(p,rest):
            match look(eligible(p,index,owner,full,marked)):
                case Inr(no):return rewrite(no,subset_current(rest,index,owner,full,marked))
                case Inl(yes):
                    return rewrite(yes,CurrentRow(selected_index(p,index,owner,full,marked,yes),
                        selected_owner(p,index,owner,full,marked,yes),not_full_view(p,index,owner,full,marked,yes),
                        subset_current(rest,index,owner,full,tagged(marked,p.node))))
