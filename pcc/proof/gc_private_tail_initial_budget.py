"""Outstanding combined survivor credits follow from the real verdict.

Normal survivors each transfer their one retained held bit at subset
completion. Dropped records already own ordinary credits. The exact
initial private budget is their sum, derived from the same Ready
unique roster and revalidation/retirement classification.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Pi,Fn,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Inl,Inr,cong,trans,sym
from pcc.proof.collection import tally
from pcc.proof.collector_refinement import look
from pcc.proof.collector_dispose import Deal,Ready,after
from pcc.proof.collector_settle import left_of,held_once,Once
from pcc.proof.collector_budget import not_left
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_clear import refs_to
from pcc.proof.callback_hold_ownership_source import Record,outcomes
from pcc.proof.callback_hold_ownership import refs_append,survivors,dropped,releases
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects
from pcc.proof.gc_callback_release_suffix import ActualVerdicts,real_survivors
from pcc.proof.gc_dropped_credit_budget import dropped_private_budget
from pcc.proof.gc_disposal_pre_release_model import pre_release_model
from pcc.proof.gc_private_tail_hold_transfer import privateized
from pcc.proof.gc_private_tail_credit_history import Budget


def remaining_held(d:Deal,ready:Ready[d],q:Nat)->Eq[refs_to(q,left_of(d.j.freed,d.items)),tally(pre_release_model(d).held(q),0)]:
    match look(d.j.freed(q)):
        case Inl(gone):return rewrite(gone,not_left(d.j.freed,d.items,q,gone))
        case Inr(stays):return rewrite(stays,held_once(d.j.freed,d.items,q,ready.once,stays))


def initial_budget_at(d:Deal,ready:Ready[d],records:List[Record],actual:ActualVerdicts[d.j.freed,records],
        same:Eq[d.items,revalidated_objects(records)],once:Once(original_objects(records)),
        credits:Pi[Nat,lambda q:Fn[Eq[1<=refs_to(q,dropped(outcomes(records))),True],Eq[1<=after(d).owners(q),True]]],q:Nat)->Eq[
            refs_to(q,releases(outcomes(records)))<=privateized(pre_release_model(d)).owners(q),True]:
    normal=trans(cong(lambda xs:refs_to(q,xs),sym(real_survivors(d.j.freed,records,actual))),
        trans(cong(lambda xs:refs_to(q,left_of(d.j.freed,xs)),sym(same)),remaining_held(d,ready,q)))
    suffix=dropped_private_budget(after(d),records,once,credits)(q)(Refl())
    total=refs_append(q,survivors(outcomes(records)),dropped(outcomes(records)))
    match look(pre_release_model(d).held(q)):
        case Inl(yes):
            one:Eq[refs_to(q,survivors(outcomes(records))),1]=trans(normal,cong(lambda bit:tally(bit,0),yes))
            return rewrite(yes,linear(total,one,suffix))
        case Inr(no):
            zero:Eq[refs_to(q,survivors(outcomes(records))),0]=trans(normal,cong(lambda bit:tally(bit,0),no))
            return rewrite(no,linear(total,zero,suffix))

def initial_budget(d:Deal,ready:Ready[d],records:List[Record],actual:ActualVerdicts[d.j.freed,records],
        same:Eq[d.items,revalidated_objects(records)],once:Once(original_objects(records)),
        credits:Pi[Nat,lambda q:Fn[Eq[1<=refs_to(q,dropped(outcomes(records))),True],Eq[1<=after(d).owners(q),True]]])->Budget(
            privateized(pre_release_model(d)),releases(outcomes(records))):
    return lambda q:initial_budget_at(d,ready,records,actual,same,once,credits,q)

