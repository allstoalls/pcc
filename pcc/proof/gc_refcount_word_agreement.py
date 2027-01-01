"""A completed ordinary source count update preserves real header agreement.

The write's old value is the actual atomic linearization point. The
abstract owner's count move therefore describes the same concrete
header word, not an independently asserted post-event count.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Pi,Fn,Type,nonneg,suc,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr,cong,trans,sym,subst,absurd,monus,And,Both
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.memory import Memory,At,Count,same_ptr
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.heap_safety import Heap,Sound,Acquire,Release,perform,Run,Then,Stop,run_good
from pcc.proof.refcount_word_history_source import retained_word,dropped_word


def CountWords(h:Heap,m:Memory)->Type:
    return Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[m.heap(q)(0),Count(nonneg(h.counts(q)))]]]


def flipped_false(q:Nat,v:Nat,no:Eq[q==v,False])->Eq[v==q,False]:
    match look(v==q):
        case Inr(other):return other
        case Inl(same):
            conflict=trans(cong(lambda n:n==v,nat_eq_true(v,q,same)),no)
            return absurd(true_is_false(v==v,nat_eq_refl(v),conflict))


def retain_at(h:Heap,m:Memory,v:Nat)->Eq[retained_word(m,v,h.counts(v)).heap(v)(0),
        Count(nonneg(perform(h,Acquire(v)).counts(v))) ]:
    same:Eq[Count(nonneg(suc(h.counts(v)))),Count(nonneg(perform(h,Acquire(v)).counts(v)))]=rewrite(nat_eq_refl(v),Refl())
    return trans(put_here(m,v,0,Count(nonneg(suc(h.counts(v))))),same)


def drop_at(h:Heap,m:Memory,v:Nat)->Eq[dropped_word(m,v,h.counts(v)).heap(v)(0),
        Count(nonneg(perform(h,Release(v)).counts(v))) ]:
    same:Eq[Count(nonneg(monus(h.counts(v),1))),Count(nonneg(perform(h,Release(v)).counts(v)))]=rewrite(nat_eq_refl(v),Refl())
    return trans(put_here(m,v,0,Count(nonneg(monus(h.counts(v),1)))),same)


def retained_header(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),q:Nat,
        live:Eq[perform(h,Acquire(v)).live(q),True])->Eq[
        retained_word(m,v,h.counts(v)).heap(q)(0),Count(nonneg(perform(h,Acquire(v)).counts(q)))]:
    match look(q==v):
        case Inl(same):
            return subst(lambda u:Eq[retained_word(m,v,h.counts(v)).heap(u)(0),
                Count(nonneg(perform(h,Acquire(v)).counts(u)))],sym(nat_eq_true(q,v,same)),retain_at(h,m,v))
        case Inr(other):
            apart:Eq[same_ptr(At(q,0),At(v,0)),False]=rewrite(other,Refl())
            same:Eq[Count(nonneg(h.counts(q))),Count(nonneg(perform(h,Acquire(v)).counts(q)))]=rewrite(flipped_false(q,v,other),Refl())
            return trans(put_away(m,v,0,Count(nonneg(suc(h.counts(v)))),q,0,apart),trans(words(q)(live),same))


def dropped_header(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),q:Nat,
        live:Eq[perform(h,Release(v)).live(q),True])->Eq[
        dropped_word(m,v,h.counts(v)).heap(q)(0),Count(nonneg(perform(h,Release(v)).counts(q)))]:
    match look(q==v):
        case Inl(same):
            return subst(lambda u:Eq[dropped_word(m,v,h.counts(v)).heap(u)(0),
                Count(nonneg(perform(h,Release(v)).counts(u)))],sym(nat_eq_true(q,v,same)),drop_at(h,m,v))
        case Inr(other):
            apart:Eq[same_ptr(At(q,0),At(v,0)),False]=rewrite(other,Refl())
            same:Eq[Count(nonneg(h.counts(q))),Count(nonneg(perform(h,Release(v)).counts(q)))]=rewrite(flipped_false(q,v,other),Refl())
            return trans(put_away(m,v,0,Count(nonneg(monus(h.counts(v),1))),q,0,apart),trans(words(q)(live),same))


def retained_count_words(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),
        positive:Eq[1<=h.counts(v),True],nonwrap:Eq[h.counts(v)<9223372036854775807,True])->CountWords(
        perform(h,Acquire(v)),retained_word(m,v,h.counts(v))):
    return lambda q:lambda live:retained_header(h,m,v,words,q,live)


def dropped_count_words(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),nonterminal:Eq[1<h.counts(v),True])->CountWords(
        perform(h,Release(v)),dropped_word(m,v,h.counts(v))):
    return lambda q:lambda live:dropped_header(h,m,v,words,q,live)


def actual_retaining_step(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),good:Sound[h],live:Eq[h.live(v),True],
        positive:Eq[1<=h.counts(v),True],nonwrap:Eq[h.counts(v)<9223372036854775807,True])->And[
        Eq[m.heap(v)(0),Count(nonneg(h.counts(v)))],
        And[Sound[perform(h,Acquire(v))],CountWords(perform(h,Acquire(v)),retained_word(m,v,h.counts(v)))]]:
    actual:Run[h,perform(h,Acquire(v))]=Then(Acquire(v),live,Stop())
    return Both(words(v)(live),Both(run_good(h,perform(h,Acquire(v)),actual,good),
        retained_count_words(h,m,v,words,positive,nonwrap)))


def actual_nonterminal_drop_step(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),good:Sound[h],
        owned:Eq[1<=h.owners(v),True],nonterminal:Eq[1<h.counts(v),True])->And[
        Eq[m.heap(v)(0),Count(nonneg(h.counts(v)))],
        And[Sound[perform(h,Release(v))],CountWords(perform(h,Release(v)),dropped_word(m,v,h.counts(v)))]]:
    actual:Run[h,perform(h,Release(v))]=Then(Release(v),owned,Stop())
    return Both(words(v)(good.owned(v)(owned)),Both(run_good(h,perform(h,Release(v)),actual,good),
        dropped_count_words(h,m,v,words,nonterminal)))
