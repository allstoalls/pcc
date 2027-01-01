"""The actual source clear stage erases the collector-held bit of every row.

The source flag wash is performed even on resurrected survivors. This
establishes the physical side of the subsequent ghost transfer from
held bit to private counted owner, without an independent assumption
that future marking ignores this collector's outstanding reference.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,Nil,Cons,Nothing,Just,Inl,Inr,cong,trans
from pcc.proof.memory import Flags,Bits,Cell,State
from pcc.proof.collector_hold import over
from pcc.proof.collector_batch import at
from pcc.proof.collector_clear import washed
from pcc.proof.collector_verdict import listed,at_same,at_other,or_other
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.runtime import impossible


def held_bit(f:Flags)->Bool:
    match f:
        case Bits(_,_,_,_,_,b5,_):return b5


def held_word(c:Cell)->Bool:
    match c:
        case State(f):return held_bit(f)
        case _:return False


def washed_zero(f:Flags)->Eq[held_bit(washed(f)),False]:
    match f:
        case Bits(_,_,_,_,_,_,_):return Refl()


def update_zero(g:Fn[Nat,Flags],u:Nat,q:Nat,prior:Eq[held_bit(g(q)),False])->Eq[held_bit(at(u,washed(g(u)),g)(q)),False]:
    match look(q==u):
        case Inl(yes):return trans(cong(held_bit,at_same(u,washed(g(u)),g,q,yes)),washed_zero(g(u)))
        case Inr(no):return trans(cong(held_bit,at_other(u,washed(g(u)),g,q,no)),prior)


def wash_preserves(g:Fn[Nat,Flags],items:List[Maybe[Nat]],q:Nat,prior:Eq[held_bit(g(q)),False])->Eq[held_bit(over(washed,g,items)(q)),False]:
    match items:
        case Nil():return prior
        case Cons(Nothing(),rest):return wash_preserves(g,rest,q,prior)
        case Cons(Just(u),rest):return wash_preserves(at(u,washed(g(u)),g),rest,q,update_zero(g,u,q,prior))


def roster_clear(g:Fn[Nat,Flags],items:List[Maybe[Nat]],q:Nat,member:Eq[listed(q,items),True])->Eq[held_bit(over(washed,g,items)(q)),False]:
    match items:
        case Nil():return impossible(member)
        case Cons(Nothing(),rest):return roster_clear(g,rest,q,member)
        case Cons(Just(u),rest):
            match look(q==u):
                case Inl(yes):return wash_preserves(at(u,washed(g(u)),g),rest,q,trans(cong(held_bit,at_same(u,washed(g(u)),g,q,yes)),washed_zero(g(u))))
                case Inr(no):return roster_clear(at(u,washed(g(u)),g),rest,q,or_other(q==u,listed(q,rest),member,no))
