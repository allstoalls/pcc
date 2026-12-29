"""Actual handover chain ownership cuts, under stopped-world admission.

The collecting, materialized, full-mark and handover flags use acquire
observations and release publication. The exact collector rechecks under
world stop, sets its ownership before the view, and keeps it across
callback windows; clearing before dematerialization is still stopped.
Any reader outside protection sees a hint, never ownership.

Under stopped-world/table ownership, _demote saves the successor before
relinking the completed block onto the handed chain; the state owns its
remaining chain, not the transferred block. Discard/lost-log cases free
only its consumed block, retaining the exact flag fallback as required.
A partial piece is marked active; _visit_young_log omits its blocks and
_young_log_reset does not detach them. _advance never demotes on the
concurrent graph-only pass. Completed/aborted handover clears activity;
the exact full collector may abort to enumerate flags. A lost-log
partial prefix may be selected by flags: it is only a conservative
candidate selection, not a reclamation proof.

The model uses a list of distinct valid block identities. It projects
completed, exclusive transitions and does not expose the intermediate
relink and cursor writes. Address entries are only hints: the stopped
_collect_logged_items admits current managed object starts or current
managed-pointer index members with the required flags, never a stale
address merely because it is in a previously discovered block.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Bool, Data, Nat

class Handover(Data):
    pass

@dataclass(frozen=True)
class H(Handover):
    pending: List[Nat]
    handed: List[Nat]
    active: Bool

def open_piece(h: Handover) -> Handover:
    return H(h.pending,h.handed,True)

def transfer(h: Handover,lost: Bool,discard: Bool) -> Handover:
    match h.pending:
        case Nil():
            return h
        case Cons(block,rest):
            if lost or discard:
                return H(rest,h.handed,h.active)
            return H(rest,Cons(block,h.handed),h.active)

def finish_piece(h: Handover) -> Handover:
    return H(h.pending,h.handed,False)

def visit(h: Handover) -> List[Nat]:
    return Nil() if h.active else h.handed

def reset(h: Handover) -> Handover:
    return H(h.pending,h.handed if h.active else Nil(),h.active)

def admitted(current_cell: Bool,current_large: Bool,required_flags: Bool) -> Bool:
    return (current_cell or current_large) and required_flags
