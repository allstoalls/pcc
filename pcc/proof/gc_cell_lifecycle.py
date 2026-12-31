"""The observed lifecycle state is LIVE only after accepted publication,
and no admitted terminal retirement leaves a positive cell query."""
from __future__ import annotations
from pcc.proof.runtime import Bool,impossible
from pcc.proof.prelude import Eq,Refl
from pcc.proof.gc_cell_lifecycle_source import Cell,Free,Reserved,Live,Invalid,Outcome,query_live,publish_cell,retire_cell,retire_live

def accepted_publish_live(observed: Cell,accepted: Eq[publish_cell(observed).accepted,True])->Eq[
        query_live(True,publish_cell(observed).state),True]:
    match observed:
        case Reserved(): return Refl()
        case Live(): return Refl()
        case Free(): return impossible(accepted)
        case Invalid(): return impossible(accepted)

def accepted_retire_free(initial: Cell,observed: Cell,accepted: Eq[retire_cell(initial,observed).accepted,True])->Eq[
        retire_cell(initial,observed).state,Free()]:
    match initial,observed:
        case Free(),_: return Refl()
        case Reserved(),Reserved(): return Refl()
        case Reserved(),Free(): return Refl()
        case Live(),Live(): return Refl()
        case Live(),Free(): return Refl()
        case Invalid(),_: return impossible(accepted)
        case Reserved(),Live(): return impossible(accepted)
        case Reserved(),Invalid(): return impossible(accepted)
        case Live(),Reserved(): return impossible(accepted)
        case Live(),Invalid(): return impossible(accepted)

def accepted_live_retire_free(observed: Cell,accepted: Eq[retire_live(observed).accepted,True])->Eq[
        retire_live(observed).state,Free()]:
    match observed:
        case Live(): return Refl()
        case Free(): return impossible(accepted)
        case Reserved(): return impossible(accepted)
        case Invalid(): return impossible(accepted)
