"""Ending the subset transfers pending held bits to ordinary private owners.

The stopped clear/free model retains a ghost collector-held bit. The
production clear loop removes that bit, and _finish_subset ends the
subset before the world resumes; survivor entries retain their actual
counted references.
This is a net accounting transfer: no count, graph or live storage
changes. It is not the earlier normal unhold, which actually decrements.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,linear,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr,sym,trans,absurd,cong
from pcc.proof.collection import tally,into
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.heap_safety import Heap,State,Sound,Good


def privateized(h:Heap)->Heap:
    return State(h.live,lambda v:tally(h.held(v),h.owners(v)),h.counts,lambda _:False,h.rooted,h.edges)


def same_count(o:Nat,i:Nat,held:Bool)->Eq[counted(o,i,held),counted(tally(held,o),i,False)]:
    match held:
        case False:return Refl()
        case True:return linear()


def private_owner_live(h:Heap,good:Sound[h],v:Nat,positive:Eq[1<=privateized(h).owners(v),True])->Eq[h.live(v),True]:
    match look(h.held(v)):
        case Inl(yes):return good.holds(v)(yes)
        case Inr(no):return good.owned(v)(trans(cong(lambda b:1<=tally(b,h.owners(v)),sym(no)),positive))


def privateized_sound(h:Heap,good:Sound[h])->Sound[privateized(h)]:
    return Good(lambda q:trans(good.exact(q),same_count(h.owners(q),into(h.edges,q),h.held(q))),
        good.sources,good.targets,lambda v:lambda some:private_owner_live(h,good,v,some),good.borrowed,
        lambda _:lambda proof:absurd(true_is_false(False,proof,Refl())))
