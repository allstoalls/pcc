"""Supply the actual stable granule-membership LiveReads argument.

The exact source query after structural/cache/radix selection only
returns 1 at LIVE. The geometric allocation identity/physical-storage
witness is separate; raw or static memberships cannot use this theorem.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Int,Fn,nonneg,impossible
from pcc.proof.prelude import Eq,Refl,And,Both,cong,sym,trans
from pcc.proof.gc_cell_lifecycle_source import Cell,Free,Reserved,Live,Invalid,query_live
from pcc.proof.managed_provenance_source import Provenance

def one(n: Int)->Bool:
    return n==nonneg(1)

def cell_word(positive: Bool)->Int:
    return nonneg(1) if positive else 0-nonneg(1)

def cell_word_positive(positive: Bool,hit: Eq[cell_word(positive)==nonneg(1),True])->Eq[positive,True]:
    match positive:
        case True: return Refl()
        case False: return impossible(hit)

def exact_live_query(exact: Bool,state: Cell,positive: Eq[query_live(exact,state),True])->And[
        Eq[exact,True],Eq[state,Live()]]:
    match state:
        case Live(): return Both(positive,Refl())
        case Free(): return impossible(positive)
        case Reserved(): return impossible(positive)
        case Invalid(): return impossible(positive)

def granule_live_read(s: Provenance,exact: Bool,state: Cell,physical_live: Bool,
        source: Eq[s.granule,cell_word(query_live(exact,state))],
        allocated: Fn[Eq[exact,True],Eq[state,Live()],Eq[physical_live,True]],
        hit: Eq[s.granule==nonneg(1),True])->Eq[physical_live,True]:
    positive=cell_word_positive(query_live(exact,state),trans(sym(cong(one,source)),hit))
    match exact_live_query(exact,state,positive):
        case Both(geometry,lifecycle): return allocated(geometry)(lifecycle)

from pcc.proof.gc_cell_storage_invariant import stored,stable_live_requires_storage

def admitted_cell_live_read(s: Provenance,exact: Bool,state: Cell,physical: Bool,
        source: Eq[s.granule,cell_word(query_live(exact,state))],
        invariant: Eq[stored(state,physical),True],
        hit: Eq[s.granule==nonneg(1),True])->Eq[physical,True]:
    return granule_live_read(s,exact,state,physical,source,
        lambda _:lambda live:stable_live_requires_storage(state,physical,invariant,live),hit)
