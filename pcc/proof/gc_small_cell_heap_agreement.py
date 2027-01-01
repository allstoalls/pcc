"""Ordinary exact object-cell publication and final release share heap identity.

A reusable machine cell has a fresh logical allocation block at reserve.
This is the successful ordinary initialized RESERVED -> LIVE path, not
the separate sole-thread magazine shortcut. The old address mapping and
actual cell geometry must identify this allocation. The LIVE -> FREE CAS
is distinct from the subsequent physical return of the allocation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,nonneg
from pcc.proof.prelude import Eq,Refl,And,Both,trans,sym,cong,subst
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.memory import Memory,At,Count,is_gone
from pcc.proof.heap_safety import Heap,Sound,Allocate,Dispose,perform,Run,Then,Stop,run_good
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_raw_birth_count_agreement import actual_birth_words
from pcc.proof.gc_raw_terminal_heap_agreement import NoOutgoing,terminal_other_word,no_outgoing_survive
from pcc.proof.raw_birth_header_source import birth_header
from pcc.proof.managed_registry_heap import born_memory,retired_memory,physical_live,retired_storage_gone
from pcc.proof.root_transfer import put_here
from pcc.proof.gc_cell_lifecycle_source import Reserved,Live,Free,publish_cell,retire_live,query_live
from pcc.proof.gc_cell_lifecycle import accepted_publish_live,accepted_live_retire_free


def actual_cell_birth(h:Heap,m:Memory,size:Nat,good:Sound[h],words:CountWords(h,m),
        fresh:Eq[h.live(m.next),False],valid:Eq[16<=size,True],keys:Fn[Nat,Nat],key:Nat,
        identity:Eq[keys(key),m.next])->And[
            Eq[query_live(True,publish_cell(Reserved()).state),True],
            And[Eq[physical_live(birth_header(m,size),keys,key),True],
            And[Sound[perform(h,Allocate(m.next))],
                CountWords(perform(h,Allocate(m.next)),birth_header(m,size))]]]:
    actual=actual_birth_words(h,m,size,good,fresh,valid,words)
    header:Eq[birth_header(m,size).heap(keys(key))(0),Count(nonneg(1))]=subst(
        lambda b:Eq[birth_header(m,size).heap(b)(0),Count(nonneg(1))],sym(identity),
        put_here(born_memory(m,size),m.next,0,Count(nonneg(1))))
    return Both(accepted_publish_live(Reserved(),Refl()),Both(cong(lambda c:not is_gone(c),header),actual))


def actual_cell_terminal(h:Heap,m:Memory,v:Nat,good:Sound[h],words:CountWords(h,m),
        zero:Eq[h.counts(v),0],unrooted:Eq[h.rooted(v),False],none:NoOutgoing(h.edges,v),
        keys:Fn[Nat,Nat],key:Nat,identity:Eq[keys(key),v])->And[
            Eq[retire_live(Live()).state,Free()],
            And[Eq[query_live(True,retire_live(Live()).state),False],
            And[Eq[physical_live(retired_memory(m,v),keys,key),False],
            And[Sound[perform(h,Dispose(v))],And[CountWords(perform(h,Dispose(v)),retired_memory(m,v)),
                Eq[perform(h,Dispose(v)).edges,h.edges]]]]]]:
    run:Run[h,perform(h,Dispose(v))]=Then(Dispose(v),Both(zero,unrooted),Stop())
    return Both(accepted_live_retire_free(Live(),Refl()),Both(Refl(),
        Both(retired_storage_gone(m,v,keys,key,identity),Both(run_good(h,perform(h,Dispose(v)),run,good),
        Both(lambda q:lambda live:terminal_other_word(h,m,v,q,words,none,live),no_outgoing_survive(h.edges,v,none))))))
