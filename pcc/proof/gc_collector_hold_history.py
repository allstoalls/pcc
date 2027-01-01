"""The actual unique selected batch admits each collector hold once.

A batch with no initial hold on its selected objects has one source
TakeHold per selected object. The modeled count increments agree
pointwise with the actual raised function, and when no prior hold is
present the resulting hold bitmap is exactly the selected identities.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,suc,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,Maybe,Nil,Cons,Nothing,Just,Inl,Inr,trans,cong,sym,absurd
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.collector_refinement import look,bor_left,or_right,true_is_false
from pcc.proof.collector_batch import at
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_settle import Once
from pcc.proof.collector_hold import raised
from pcc.proof.heap_safety import Heap,Hold,perform
from pcc.proof.gc_refcount_word_agreement import flipped_false
from pcc.proof.gc_source_mutator_history import SourceHistory,NoSteps,NextStep,TakeHold


def hold_all(h:Heap,items:List[Maybe[Nat]])->Heap:
    match items:
        case Nil():return h
        case Cons(Nothing(),rest):return hold_all(h,rest)
        case Cons(Just(v),rest):return hold_all(perform(h,Hold(v)),rest)


def tail_distinct(u:Nat,q:Nat,rest:List[Maybe[Nat]],not_again:Eq[listed(u,rest),False],
        member:Eq[listed(q,rest),True])->Eq[u==q,False]:
    match look(u==q):
        case Inr(no):return no
        case Inl(yes):
            match nat_eq_true(u,q,yes):
                case Refl():return absurd(true_is_false(listed(q,rest),member,not_again))


def source_holds(h:Heap,items:List[Maybe[Nat]],once:Once(items),
        live:Pi[Nat,lambda q:Fn[Eq[listed(q,items),True],Eq[h.live(q),True]]],
        fresh:Pi[Nat,lambda q:Fn[Eq[listed(q,items),True],Eq[h.held(q),False]]])->SourceHistory[h,hold_all(h,items)]:
    match items:
        case Nil():return NoSteps()
        case Cons(Nothing(),rest):return source_holds(h,rest,once,live,fresh)
        case Cons(Just(v),rest):
            match once:
                case Both(no_repeat,tail_once):
                    here=bor_left(v==v,listed(v,rest),nat_eq_refl(v))
                    next_heap=perform(h,Hold(v))
                    tail_live:Pi[Nat,lambda q:Fn[Eq[listed(q,rest),True],Eq[next_heap.live(q),True]]]=lambda q:lambda member:live(q)(or_right(q==v,listed(q,rest),member))
                    tail_fresh:Pi[Nat,lambda q:Fn[Eq[listed(q,rest),True],Eq[next_heap.held(q),False]]]=lambda q:lambda member:rewrite(tail_distinct(v,q,rest,no_repeat,member),fresh(q)(or_right(q==v,listed(q,rest),member)))
                    return NextStep(TakeHold(v),Both(live(v)(here),fresh(v)(here)),source_holds(next_heap,rest,tail_once,tail_live,tail_fresh))


def at_agrees(a:Fn[Nat,Nat],b:Fn[Nat,Nat],agree:Pi[Nat,lambda q:Eq[a(q),b(q)]],v:Nat,q:Nat)->Eq[
        at(v,suc(a(v)),a)(q),at(v,suc(b(v)),b)(q)]:
    match look(q==v):
        case Inl(yes):return rewrite(yes,cong(suc,agree(v)))
        case Inr(no):return rewrite(no,agree(q))


def raised_agrees(a:Fn[Nat,Nat],b:Fn[Nat,Nat],agree:Pi[Nat,lambda q:Eq[a(q),b(q)]],
        items:List[Maybe[Nat]],q:Nat)->Eq[raised(a,items)(q),raised(b,items)(q)]:
    match items:
        case Nil():return agree(q)
        case Cons(Nothing(),rest):return raised_agrees(a,b,agree,rest,q)
        case Cons(Just(v),rest):return raised_agrees(at(v,suc(a(v)),a),at(v,suc(b(v)),b),
            lambda u:at_agrees(a,b,agree,v,u),rest,q)


def single_hold_counts(h:Heap,v:Nat,q:Nat)->Eq[perform(h,Hold(v)).counts(q),at(v,suc(h.counts(v)),h.counts)(q)]:
    match look(q==v):
        case Inl(yes):
            match nat_eq_true(q,v,yes):
                case Refl():return rewrite(nat_eq_refl(v),Refl())
        case Inr(no):return rewrite(no,rewrite(flipped_false(q,v,no),Refl()))


def hold_counts(h:Heap,items:List[Maybe[Nat]],q:Nat)->Eq[hold_all(h,items).counts(q),raised(h.counts,items)(q)]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return hold_counts(h,rest,q)
        case Cons(Just(v),rest):
            return trans(hold_counts(perform(h,Hold(v)),rest,q),
                raised_agrees(perform(h,Hold(v)).counts,at(v,suc(h.counts(v)),h.counts),
                    lambda u:single_hold_counts(h,v,u),rest,q))


def eq_flip(a:Nat,b:Nat)->Eq[a==b,b==a]:
    match look(a==b):
        case Inl(yes):
            match nat_eq_true(a,b,yes):
                case Refl():return Refl()
        case Inr(no):return trans(no,sym(flipped_false(a,b,no)))


def or_order(a:Bool,b:Bool,c:Bool)->Eq[(a or b) or c,b or (a or c)]:
    match a,b,c:
        case True,True,_:return Refl()
        case True,False,_:return Refl()
        case False,True,_:return Refl()
        case False,False,_:return Refl()


def hold_bits(h:Heap,items:List[Maybe[Nat]],q:Nat)->Eq[hold_all(h,items).held(q),h.held(q) or listed(q,items)]:
    match items:
        case Nil():
            match h.held(q):
                case True:return Refl()
                case False:return Refl()
        case Cons(Nothing(),rest):return hold_bits(h,rest,q)
        case Cons(Just(v),rest):
            return trans(hold_bits(perform(h,Hold(v)),rest,q),trans(
                or_order(v==q,h.held(q),listed(q,rest)),
                cong(lambda b:h.held(q) or (b or listed(q,rest)),eq_flip(v,q))))


def exact_new_holds(h:Heap,items:List[Maybe[Nat]],none:Pi[Nat,lambda q:Eq[h.held(q),False]],q:Nat)->Eq[
        hold_all(h,items).held(q),listed(q,items)]:
    return trans(hold_bits(h,items,q),cong(lambda b:b or listed(q,items),none(q)))
