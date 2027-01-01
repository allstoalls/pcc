"""Connect the actual flag/hold pass to the source counted hold history.

The Answered witness describes the physical post-hold memory of the
selected array. Exactly those unique selected live objects acquire
a hold and one count, on top of the prior count observation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,And,Both,List,Maybe,Nil,Cons,Nothing,Just,Refl,trans,sym,cong
from pcc.proof.memory import Memory,Flags,Count,Out
from pcc.proof.heap_safety import Heap,Sound,Hold,perform
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_hold import Answered,raised
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_source_mutator_history import SourceHistory,source_sound
from pcc.proof.gc_collector_hold_history import hold_all,source_holds,hold_counts,exact_new_holds


def hold_lives(h:Heap,items:List[Maybe[Nat]],q:Nat)->Eq[hold_all(h,items).live(q),h.live(q)]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return hold_lives(h,rest,q)
        case Cons(Just(v),rest):return hold_lives(perform(h,Hold(v)),rest,q)


def actual_hold_history(s:Ground,h:Heap,g:Fn[Nat,Flags],items:List[Maybe[Nat]],code:Int,out:Out[Int],
        actual:Answered[s,g,raised(h.counts,items),code,out],good:Sound[h],once:Once(items),
        live:Pi[Nat,lambda q:Fn[Eq[listed(q,items),True],Eq[h.live(q),True]]],
        fresh:Pi[Nat,lambda q:Eq[h.held(q),False]],same_lives:Pi[Nat,lambda q:Eq[s.thing(q),h.live(q)]])->And[
            SourceHistory[h,hold_all(h,items)],
            And[Sound[hold_all(h,items)],And[CountWords(hold_all(h,items),actual.after),
            Pi[Nat,lambda q:Eq[hold_all(h,items).held(q),listed(q,items)]]]]]:
    history=source_holds(h,items,once,live,lambda q:lambda _:fresh(q))
    final=hold_all(h,items)
    words:CountWords(final,actual.after)=lambda q:lambda alive:trans(
        actual.kept.counted(q)(trans(same_lives(q),trans(sym(hold_lives(h,items,q)),alive))),
        sym(cong(lambda n:Count(nonneg(n)),hold_counts(h,items,q))))
    return Both(history,Both(source_sound(h,final,history,good),Both(words,lambda q:exact_new_holds(h,items,fresh,q))))
