"""An owned FILE operation and its stable strong lower-chain cannot be swept.

The registered frame and its live slot are checked at the native source
boundary. A stopped-view witness supplies the real root roster, complete
strong-edge graph and exact reference counts. This theorem uses the
collector's proved verdict, including mixed in-/out-of-batch edges; it
does not assume that all file layers were selected into a collection.
Explicit close, detach or foreign recode while an operation is in progress
are different resource transitions and are not covered by this theorem.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.collection import Edge, Exact, Member, Ref, clash, look, or_left, or_right, reclaimed
from pcc.proof.collector_runtime import Roots, Kinds, is_root
from pcc.proof.collector_roots import in_groups, named
from pcc.proof.collector_lists import some_pinned
from pcc.proof.collector_frames import in_frames
from pcc.proof.collector_safety import Marked, closed, unrooted, unowned
from pcc.proof.memory import Flags
from pcc.proof.prelude import Eq, Inl, Inr, List, Refl, Empty, absurd
from pcc.proof.runtime import Bool, Data, Fn, Nat, linear

class LowerChain[edges: List[Edge], first: Nat, last: Nat](Data):
    """Every successive native lower slot contributes a strong edge."""

@dataclass(frozen=True)
class ThisFile[edges: List[Edge], first: Nat](LowerChain[edges, first, first]):
    pass

@dataclass(frozen=True)
class ThroughLower[edges: List[Edge], first: Nat, last: Nat](
        LowerChain[edges, first, last]):
    middle: Nat
    prior: LowerChain[edges, first, middle]
    lower: Member[Ref(middle, last), edges]

def frame_seeds(r: Roots, own: Fn[Nat, Flags], v: Nat,
                present: Eq[in_groups(v, r.frames), True]) -> Eq[is_root(r, own, v), True]:
    return or_right(some_pinned(own, v, r.pins),
                    in_frames(v, r.stack) or (in_groups(v, r.frames) or
                    (in_groups(v, r.waiting) or named(v, r.handles))),
                    or_right(in_frames(v, r.stack),
                             in_groups(v, r.frames) or (in_groups(v, r.waiting) or named(v, r.handles)),
                             or_left(in_groups(v, r.frames), in_groups(v, r.waiting) or named(v, r.handles), present)))

def lower_gone_implies_first_gone(
        batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat],
        held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool],
        exact: Exact(edges, owners, counts, held),
        verdict: Marked[batch, edges, counts, held, rooted, finalized, marked],
        first: Nat, last: Nat, chain: LowerChain[edges, first, last],
        gone: Eq[reclaimed(batch, marked, last), True]) -> Eq[reclaimed(batch, marked, first), True]:
    match chain:
        case ThisFile():
            return gone
        case ThroughLower(middle, prior, lower):
            return lower_gone_implies_first_gone(batch, edges, owners, counts, held, rooted,
                    finalized, marked, exact, verdict, first, middle, prior,
                    closed(batch, edges, owners, counts, held, rooted, finalized, marked,
                           exact, verdict, middle, last, lower, gone))

def registered_file_chain_survives(
        batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat],
        held: Fn[Nat, Bool], r: Roots, own: Fn[Nat, Flags], finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool],
        exact: Exact(edges, owners, counts, held),
        verdict: Marked[batch, edges, counts, held, lambda v: is_root(r, own, v), finalized, marked],
        first: Nat, last: Nat, chain: LowerChain[edges, first, last],
        present: Eq[in_groups(first, r.frames), True]) -> Eq[reclaimed(batch, marked, last), False]:
    match look(reclaimed(batch, marked, last)):
        case Inr(survives):
            return survives
        case Inl(gone):
            return absurd(clash(is_root(r, own, first),
                frame_seeds(r, own, first, present),
                unrooted(batch, edges, counts, held, lambda v: is_root(r, own, v), finalized, marked,
                    verdict, first, lower_gone_implies_first_gone(batch, edges, owners, counts, held,
                        lambda v: is_root(r, own, v), finalized, marked, exact, verdict, first, last, chain, gone))))

def counted_file_chain_survives(
        batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat],
        held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool],
        exact: Exact(edges, owners, counts, held),
        verdict: Marked[batch, edges, counts, held, rooted, finalized, marked],
        first: Nat, last: Nat, chain: LowerChain[edges, first, last],
        retained: Eq[1 <= owners(first), True]) -> Eq[reclaimed(batch, marked, last), False]:
    match look(reclaimed(batch, marked, last)):
        case Inr(survives):
            return survives
        case Inl(gone):
            zero = unowned(batch, edges, owners, counts, held, rooted, finalized, marked,
                    exact, verdict, first, lower_gone_implies_first_gone(batch, edges, owners, counts, held,
                        rooted, finalized, marked, exact, verdict, first, last, chain, gone))
            return absurd(linear(retained, zero))

from pcc.proof.file_blocking_roots_source import first_slot, slot_bytes, owned_slots, borrowed_slots, cleanup_start
from pcc.proof.fixed_owner_slots_source import file_offset
from pcc.proof.fixed_owner_slots import file_offset_contract

def first_input_at_zero() -> Eq[first_slot() * slot_bytes(), 0]:
    return Refl()

def first_is_copied() -> Eq[first_slot() < borrowed_slots(), True]:
    return Refl()

def first_is_owned() -> Eq[first_slot() < owned_slots(), True]:
    return Refl()

def first_is_cleaned_after_wait() -> Eq[first_slot() <= cleanup_start(), True]:
    return Refl()

def native_lower_is_first_visitor_slot() -> Eq[file_offset(0), 56]:
    return file_offset_contract(0)
