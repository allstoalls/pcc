"""Cell lifecycle word implies allocated physical storage across transitions.

The allocation identity and actual storage-valid observation for the CAS
word are required across threads. RESERVED and LIVE are the two private or
published allocated states; a terminal FREE cell may still be owned until
returned to the allocator. An invalid word is not positive provenance and
does not authorize a physical free.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Fn,impossible
from pcc.proof.prelude import Eq,Refl
from pcc.proof.gc_cell_lifecycle_source import Cell,Free,Reserved,Live,Invalid,publish_cell,retire_cell,retire_live

def needs_storage(state: Cell)->Bool:
    match state:
        case Reserved(): return True
        case Live(): return True
        case _: return False

def stored(state: Cell,physical: Bool)->Bool:
    return not needs_storage(state) or physical

def reserve_storage()->Eq[stored(Reserved(),True),True]:
    return Refl()

def publication_preserves(observed: Cell,physical: Bool,prior: Eq[stored(observed,physical),True])->Eq[
        stored(publish_cell(observed).state,physical),True]:
    match observed:
        case Reserved(): return prior
        case Live(): return prior
        case Free(): return Refl()
        case Invalid(): return Refl()

def retirement_preserves(initial: Cell,observed: Cell,physical: Bool,
        before: Eq[stored(initial,physical),True],at_cas: Eq[stored(observed,physical),True])->Eq[
        stored(retire_cell(initial,observed).state,physical),True]:
    match initial,observed:
        case Free(),_: return Refl()
        case Reserved(),Reserved(): return Refl()
        case Reserved(),Free(): return Refl()
        case Live(),Live(): return Refl()
        case Live(),Free(): return Refl()
        case Invalid(),_: return before
        case Reserved(),Live(): return at_cas
        case Reserved(),Invalid(): return at_cas
        case Live(),Reserved(): return at_cas
        case Live(),Invalid(): return at_cas

def fast_retirement_preserves(observed: Cell,physical: Bool,prior: Eq[stored(observed,physical),True])->Eq[
        stored(retire_live(observed).state,physical),True]:
    match observed:
        case Live(): return Refl()
        case Free(): return prior
        case Reserved(): return prior
        case Invalid(): return prior

def release_retired_storage()->Eq[stored(Free(),False),True]:
    return Refl()

def stable_live_requires_storage(state: Cell,physical: Bool,prior: Eq[stored(state,physical),True],
        live: Eq[state,Live()])->Eq[physical,True]:
    match state:
        case Live(): return prior
        case Free(): return impossible(live)
        case Reserved(): return impossible(live)
        case Invalid(): return impossible(live)
