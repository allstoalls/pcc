"""Exact held-bit roster after revalidating the original callback records.

The input is the actual original distinct selected hold roster, preserved
through the admitted callback phase. A rejected record transfers its old
hold to one private counted owner without a second physical header
change. A valid record retains its hold. The revalidated roster is
therefore the exact modeled held bitmap, not a separate premise.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Cons,Inl,Inr,trans,sym,absurd
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl,bor_left as left_false,bor_right as right_false
from pcc.proof.collector_refinement import look,bor_left,or_right,true_is_false
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed,or_other
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured,valid
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects,absent_stays_absent
from pcc.proof.gc_callback_hold_reclassify import reclassified,reclassified_count,reclassified_no_hold,reclassified_sound
from pcc.proof.gc_source_mutator_history import SourceHistory,NextStep,NoSteps,ReclassifyRecord
from pcc.proof.gc_refcount_word_agreement import flipped_false
from pcc.proof.gc_collector_hold_history import tail_distinct


def adjusted(h:Heap,records:List[Record])->Heap:
    match records:
        case Nil():return h
        case Cons(EmptyRecord(),rest):return adjusted(h,rest)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest):
            return adjusted(h,rest) if valid(Captured(obj,saved,current,owner,held,retire)) else adjusted(reclassified(h,obj),rest)


def held_other(h:Heap,v:Nat,q:Nat,apart:Eq[q==v,False])->Eq[reclassified(h,v).held(q),h.held(q)]:
    return rewrite(flipped_false(q,v,apart),Refl())


def adjustment_counts(h:Heap,records:List[Record],q:Nat)->Eq[adjusted(h,records).counts(q),h.counts(q)]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return adjustment_counts(h,rest,q)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest):
            match look(valid(Captured(obj,saved,current,owner,held,retire))):
                case Inl(yes):return rewrite(yes,adjustment_counts(h,rest,q))
                case Inr(no):return rewrite(no,trans(adjustment_counts(reclassified(h,obj),rest,q),reclassified_count(h,obj,q)))


def adjustment_history(h:Heap,records:List[Record],once:Once(original_objects(records)),good:Sound[h],
        held_all:Pi[Nat,lambda q:Fn[Eq[listed(q,original_objects(records)),True],Eq[h.held(q),True]]])->SourceHistory[h,adjusted(h,records)]:
    match records:
        case Nil():return NoSteps()
        case Cons(EmptyRecord(),rest):return adjustment_history(h,rest,once,good,held_all)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest):
            here=bor_left(obj==obj,listed(obj,original_objects(rest)),nat_eq_refl(obj))
            match look(valid(Captured(obj,saved,current,owner,held,retire))):
                case Inl(yes):
                    return rewrite(yes,adjustment_history(h,rest,once.right,good,
                        lambda q:lambda member:held_all(q)(or_right(q==obj,listed(q,original_objects(rest)),member))))
                case Inr(no):
                    credit=held_all(obj)(here)
                    live=good.holds(obj)(credit)
                    nxt=reclassified(h,obj)
                    tail_held:Pi[Nat,lambda q:Fn[Eq[listed(q,original_objects(rest)),True],Eq[nxt.held(q),True]]]=lambda q:lambda member:trans(
                        held_other(h,obj,q,flipped_false(obj,q,tail_distinct(obj,q,original_objects(rest),once.left,member))),
                        held_all(q)(or_right(q==obj,listed(q,original_objects(rest)),member)))
                    history=adjustment_history(nxt,rest,once.right,reclassified_sound(h,obj,good,live,credit),tail_held)
                    return rewrite(no,NextStep(ReclassifyRecord(obj,saved,current,owner,held,retire),Both(no,Both(live,credit)),history))


def adjustment_outside(h:Heap,records:List[Record],q:Nat,absent:Eq[listed(q,original_objects(records)),False])->Eq[
        adjusted(h,records).held(q),h.held(q)]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return adjustment_outside(h,rest,q,absent)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest):
            away=left_false(q==obj,listed(q,original_objects(rest)),absent)
            tail=right_false(q==obj,listed(q,original_objects(rest)),absent)
            match look(valid(Captured(obj,saved,current,owner,held,retire))):
                case Inl(yes):return rewrite(yes,adjustment_outside(h,rest,q,tail))
                case Inr(no):return rewrite(no,trans(adjustment_outside(reclassified(h,obj),rest,q,tail),held_other(h,obj,q,away)))


def adjustment_member(h:Heap,records:List[Record],once:Once(original_objects(records)),q:Nat,
        member:Eq[listed(q,original_objects(records)),True],active:Eq[h.held(q),True])->Eq[
            adjusted(h,records).held(q),listed(q,revalidated_objects(records))]:
    match records:
        case Nil():return absurd(true_is_false(False,member,Refl()))
        case Cons(EmptyRecord(),rest):return adjustment_member(h,rest,once,q,member,active)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest):
            match look(q==obj):
                case Inl(here):
                    match nat_eq_true(q,obj,here):
                        case Refl():
                            match look(valid(Captured(obj,saved,current,owner,held,retire))):
                                case Inl(yes):return rewrite(yes,rewrite(nat_eq_refl(obj),
                                    trans(adjustment_outside(h,rest,obj,once.left),active)))
                                case Inr(no):return rewrite(no,trans(adjustment_outside(reclassified(h,obj),rest,obj,once.left),
                                    trans(reclassified_no_hold(h,obj),sym(absent_stays_absent(rest,obj,once.left)))))
                case Inr(away):
                    tail=or_other(q==obj,listed(q,original_objects(rest)),member,away)
                    match look(valid(Captured(obj,saved,current,owner,held,retire))):
                        case Inl(yes):return rewrite(yes,rewrite(away,adjustment_member(h,rest,once.right,q,tail,active)))
                        case Inr(no):return rewrite(no,adjustment_member(reclassified(h,obj),rest,once.right,q,tail,
                            trans(held_other(h,obj,q,away),active)))


def exact_revalidated_holds(h:Heap,records:List[Record],once:Once(original_objects(records)),
        prior:Pi[Nat,lambda q:Eq[h.held(q),listed(q,original_objects(records))]],q:Nat)->Eq[
            adjusted(h,records).held(q),listed(q,revalidated_objects(records))]:
    match look(listed(q,original_objects(records))):
        case Inl(yes):return adjustment_member(h,records,once,q,yes,trans(prior(q),yes))
        case Inr(no):return trans(adjustment_outside(h,records,q,no),trans(prior(q),trans(no,sym(absent_stays_absent(records,q,no)))))
