"""Actual checked retain/drop cuts, including last-owner count zero.

The storage stays in the modeled live set at this cut. A later
deallocator, callback, resurrection, or deferred owner transfer is
not silently classified as an already completed physical retirement.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg,rewrite
from pcc.proof.prelude import Eq,And,Both,Refl
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collection import into
from pcc.proof.memory import Memory
from pcc.proof.heap_safety import Heap,Sound,Acquire,Release,Run,Then,Stop,perform,run_good,uncounted
from pcc.proof.gc_refcount_word_agreement import CountWords,retained_header,dropped_header
from pcc.proof.checked_count_words_source import checked_retain,checked_drop


def actual_checked_retain(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),good:Sound[h],
        live:Eq[h.live(v),True],nonwrap:Eq[h.counts(v)<9223372036854775807,True])->And[
        Sound[perform(h,Acquire(v))],CountWords(perform(h,Acquire(v)),checked_retain(m,v,h.counts(v)))]:
    run:Run[h,perform(h,Acquire(v))]=Then(Acquire(v),live,Stop())
    return Both(run_good(h,perform(h,Acquire(v)),run,good),lambda q:lambda alive:retained_header(h,m,v,words,q,alive))


def actual_checked_drop(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),good:Sound[h],
        owned:Eq[1<=h.owners(v),True],positive:Eq[1<=h.counts(v),True])->And[
        Sound[perform(h,Release(v))],CountWords(perform(h,Release(v)),checked_drop(m,v,h.counts(v)))]:
    run:Run[h,perform(h,Release(v))]=Then(Release(v),owned,Stop())
    return Both(run_good(h,perform(h,Release(v)),run,good),lambda q:lambda alive:dropped_header(h,m,v,words,q,alive))


def terminal_count(h:Heap,v:Nat,last:Eq[h.counts(v),1])->Eq[perform(h,Release(v)).counts(v),0]:
    return rewrite(nat_eq_refl(v),rewrite(last,Refl()))


def terminal_checked_drop(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),good:Sound[h],
        owned:Eq[1<=h.owners(v),True],last:Eq[h.counts(v),1])->And[
        Sound[perform(h,Release(v))],And[CountWords(perform(h,Release(v)),checked_drop(m,v,h.counts(v))),
            And[Eq[perform(h,Release(v)).counts(v),0],
                And[Eq[perform(h,Release(v)).owners(v),0],Eq[into(perform(h,Release(v)).edges,v),0]]]]]:
    proof=actual_checked_drop(h,m,v,words,good,owned,rewrite(last,Refl()))
    zero=terminal_count(h,v,last)
    return Both(proof.left,Both(proof.right,Both(zero,uncounted(perform(h,Release(v)),v,proof.left,zero))))
