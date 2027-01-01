"""Permanent counted credit and a single serialized dictionary identity."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Maybe,Just,Nothing
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.memory import Memory,Link,At
from pcc.proof.heap_safety import Heap,Sound,Release,Run,Then,Stop,perform,run_good
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_counted_root_moves import root_transfer_different_retains_owner
from pcc.proof.interpreter_dict_publication_source import selected,publish,published_dict


def first_publication(v:Nat)->Eq[publish(Nothing(),v),Just(v)]:
    return Refl()


def subsequent_publications(v:Nat,candidate:Nat)->Eq[publish(Just(v),candidate),Just(v)]:
    return Refl()


def all_publish(slot:Maybe[Nat],contenders:list[Nat])->Maybe[Nat]:
    match contenders:
        case []:return slot
        case [candidate,*rest]:return all_publish(publish(slot,candidate),rest)


def stable_cache(v:Nat,contenders:list[Nat])->Eq[all_publish(Just(v),contenders),Just(v)]:
    match contenders:
        case []:return Refl()
        case [candidate,*rest]:return stable_cache(v,rest)


def first_wins(v:Nat,rest:list[Nat])->Eq[all_publish(Nothing(),[v,*rest]),Just(v)]:
    return stable_cache(v,rest)


def actual_winner(h:Heap,m:Memory,slot:Nat,v:Nat,words:CountWords(h,m),good:Sound[h],
        owned:Eq[1<=h.owners(v),True])->And[Eq[published_dict(m,slot,v).globals(slot),Link(At(v,0))],
            And[CountWords(h,published_dict(m,slot,v)),Eq[h.live(v),True]]]:
    return Both(rewrite(nat_eq_refl(slot),Refl()),Both(words,good.owned(v)(owned)))


def loser_unlocked(h:Heap,winner:Nat,candidate:Nat,good:Sound[h],
        distinct:Eq[candidate==winner,False],retire:Eq[1<=h.owners(candidate),True],keep:Eq[1<=h.owners(winner),True])->And[
            Sound[perform(h,Release(candidate))],Eq[1<=perform(h,Release(candidate)).owners(winner),True]]:
    run:Run[h,perform(h,Release(candidate))]=Then(Release(candidate),retire,Stop())
    return Both(run_good(h,perform(h,Release(candidate)),run,good),
        root_transfer_different_retains_owner(h,candidate,winner,distinct,keep))
