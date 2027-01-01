"""Distinguish raw weak-candidate rearm from the final inline rearm.

The raw helper clears the weak candidate bit on every present node, then
sets it exactly when the mark bit is absent. The final inline loop only
sets it on dead rows. They agree after a recheck reset and monotone mark
growth, because that reset erased the weak-candidate bit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr,cong,trans
from pcc.proof.memory import Flags,Bits,flags_and,flags_not
from pcc.proof.collector_hold import armed,rearmed,over
from pcc.proof.collector_progress import seen,lit,Grown
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_batch import Recheck,turned


def weak(f:Flags)->Bool:
    match f:
        case Bits(_,_,_,_,w,_,_):return w


def without_weak(f:Flags)->Flags:
    return flags_and(f,flags_not(Bits(False,False,False,False,True,False,False)))


def raw_rearmed(f:Flags)->Flags:
    base=without_weak(f)
    return armed(base) if unmarked(base) else base


def raw_exact(f:Flags)->And[Eq[seen(raw_rearmed(f)),seen(f)],Eq[weak(raw_rearmed(f)),unmarked(f)]]:
    match f:
        case Bits(mark,a,b,c,w,e,p):
            match mark:
                case True:return Both(Refl(),Refl())
                case False:return Both(Refl(),Refl())


def raw_idempotent(f:Flags)->Eq[raw_rearmed(raw_rearmed(f)),raw_rearmed(f)]:
    match f:
        case Bits(mark,a,b,c,w,e,p):
            match mark:
                case True:return Refl()
                case False:return Refl()


def reset_no_weak(f:Flags)->Eq[weak(turned(Recheck(),f)),False]:
    match f:
        case Bits(_,_,_,_,_,_,_):return Refl()


def mark_preserves_weak(f:Flags)->Eq[weak(lit(f)),weak(f)]:
    match f:
        case Bits(_,_,_,_,_,_,_):return Refl()


def marked_reset_no_weak(f:Fn[Nat,Flags],g:Fn[Nat,Flags],growth:Grown(lambda v:turned(Recheck(),f(v)),g),
        v:Nat)->Eq[weak(g(v)),False]:
    match growth(v):
        case Inl(same):return trans(cong(weak,same),reset_no_weak(f(v)))
        case Inr(marked):return trans(cong(weak,marked),trans(mark_preserves_weak(turned(Recheck(),f(v))),reset_no_weak(f(v))))


def raw_inline_same(f:Flags,no_weak:Eq[weak(f),False])->Eq[raw_rearmed(f),rearmed(f)]:
    match f:
        case Bits(mark,a,b,c,w,e,p):
            match no_weak:
                case Refl():
                    match mark:
                        case True:return Refl()
                        case False:return Refl()


def reset_raw_and_inline_agree(f:Fn[Nat,Flags],g:Fn[Nat,Flags],growth:Grown(lambda v:turned(Recheck(),f(v)),g),
        v:Nat)->Eq[raw_rearmed(g(v)),rearmed(g(v))]:
    return raw_inline_same(g(v),marked_reset_no_weak(f,g,growth,v))

from pcc.proof.prelude import List,Maybe,Nil,Cons,Nothing,Just,sym,absurd
from pcc.proof.collector_batch import at
from pcc.proof.collector_verdict import at_same,at_other,listed,or_other
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_clear import head_false,rest_false


def raw_update_mark(g:Fn[Nat,Flags],u:Nat,v:Nat)->Eq[
        seen(at(u,raw_rearmed(g(u)),g)(v)),seen(g(v))]:
    match look(v==u):
        case Inl(same):
            return trans(cong(seen,at_same(u,raw_rearmed(g(u)),g,v,same)),
                trans(raw_exact(g(u)).left,cong(lambda q:seen(g(q)),sym(nat_eq_true(v,u,same)))))
        case Inr(no):return cong(seen,at_other(u,raw_rearmed(g(u)),g,v,no))


def raw_roster_mark(g:Fn[Nat,Flags],items:List[Maybe[Nat]],v:Nat)->Eq[
        seen(over(lambda f:raw_rearmed(f),g,items)(v)),seen(g(v))]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return raw_roster_mark(g,rest,v)
        case Cons(Just(u),rest):
            return trans(raw_roster_mark(at(u,raw_rearmed(g(u)),g),rest,v),raw_update_mark(g,u,v))


def raw_roster_absent(g:Fn[Nat,Flags],items:List[Maybe[Nat]],v:Nat,absent:Eq[listed(v,items),False])->Eq[
        over(lambda f:raw_rearmed(f),g,items)(v),g(v)]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return raw_roster_absent(g,rest,v,absent)
        case Cons(Just(u),rest):
            no=head_false(v==u,listed(v,rest),absent)
            tail=rest_false(v==u,listed(v,rest),absent)
            return trans(raw_roster_absent(at(u,raw_rearmed(g(u)),g),rest,v,tail),at_other(u,raw_rearmed(g(u)),g,v,no))


def raw_unmarked(f:Flags)->Eq[unmarked(raw_rearmed(f)),unmarked(f)]:
    match f:
        case Bits(mark,a,b,c,w,e,p):
            match mark:
                case True:return Refl()
                case False:return Refl()


def raw_update_unmarked(g:Fn[Nat,Flags],u:Nat,v:Nat)->Eq[
        unmarked(at(u,raw_rearmed(g(u)),g)(v)),unmarked(g(v))]:
    match look(v==u):
        case Inl(same):
            return trans(cong(unmarked,at_same(u,raw_rearmed(g(u)),g,v,same)),
                trans(raw_unmarked(g(u)),cong(lambda q:unmarked(g(q)),sym(nat_eq_true(v,u,same)))))
        case Inr(no):return cong(unmarked,at_other(u,raw_rearmed(g(u)),g,v,no))


def raw_roster_exact(g:Fn[Nat,Flags],items:List[Maybe[Nat]],v:Nat,member:Eq[listed(v,items),True])->Eq[
        weak(over(lambda f:raw_rearmed(f),g,items)(v)),unmarked(g(v))]:
    match items:
        case Nil():return absurd(true_is_false(False,member,Refl()))
        case Cons(Nothing(),rest):return raw_roster_exact(g,rest,v,member)
        case Cons(Just(u),rest):
            next=at(u,raw_rearmed(g(u)),g)
            match look(listed(v,rest)):
                case Inl(yes):
                    return trans(raw_roster_exact(next,rest,v,yes),raw_update_unmarked(g,u,v))
                case Inr(no):
                    match look(v==u):
                        case Inr(away):return absurd(true_is_false(listed(v,rest),or_other(v==u,listed(v,rest),member,away),no))
                        case Inl(same):
                            return trans(cong(weak,raw_roster_absent(next,rest,v,no)),
                                trans(cong(weak,at_same(u,raw_rearmed(g(u)),g,v,same)),
                                    trans(raw_exact(g(u)).right,cong(lambda q:unmarked(g(q)),sym(nat_eq_true(v,u,same))))))
