"""Local ownership at the actual ordinary full-header FUNC lexical cut.

The old ownership proof and the full-header refinement execute the very
same projected prefix. Equality of those successful results identifies
its two named post-states. We use that equality, not equality between
the different physical and projected header representations, to connect
the full source run to the counted Allocate-then-Link heap. This is the
valid supplied-tuple path before tracking; it does not assert registration,
root transfer, heap-wide materialization, collection, or concurrency.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collection import Member, Ref
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_counted_walk import same_done
from pcc.proof.collector_fresh_memory import Fresh
from pcc.proof.fixed_owner_slots_source import func_whole
from pcc.proof.full_func_header_alloc import HeaderPair
from pcc.proof.full_func_lexical_prefix import FullLexicalPair, actual_full_lexical_pair
from pcc.proof.full_header_prefix_frames import transport_pair
from pcc.proof.func_capture_prefix_model import RoleValues
from pcc.proof.func_capture_reached_ownership import allocated_capture_heap, tuple_owner_after_alloc
from pcc.proof.func_capture_source import func_initial_words
from pcc.proof.func_capture_words import PointerWord
from pcc.proof.func_lexical_return import OwnedLexical, actual_supplied_lexical_owned, forget_lexical
from pcc.proof.heap_safety import Heap, Owned, Reach, Sound, Through, named_is_live
from pcc.proof.memory import At, Count, Field, Link, Memory, Null, Ptr, State, World, cell, is_null
from pcc.proof.prelude import And, Both, Eq, List, Refl, cong, sym, trans
from pcc.proof.root_transfer import disabled
from pcc.proof.runtime import Data, Nat, nonneg, rewrite


def projected_posts_agree(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                          heap: Heap,words: List[PointerWord],
                          pair: FullLexicalPair[w,h,m,n,entry,tuple_,name,heap.counts(tuple_),words],
                          prior: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words]) -> Eq[
    pair.projected.reached.post,prior.owned.fields.source.reached.post]:
    # The two Done results are equal because their source execution is
    # identical. Forgetting only the return value gives Done(_, unit),
    # whose memory component is injective. The full post is NOT equated.
    return same_done(pair.projected.reached.post,prior.owned.fields.source.reached.post,
        cong(forget_lexical,trans(sym(pair.projected_execution),prior.execution)))


def full_count_word(full: Memory,projected: Memory,owner: Nat,subject: Nat,model: Heap,
                    frame: HeaderPair[full,projected,owner,0],
                    counted: Eq[cell(projected,At(subject,0),0),Count(nonneg(model.counts(subject)))]) -> Eq[
    cell(full,At(subject,0),0),Count(nonneg(model.counts(subject)))]:
    # Both counts are at offset zero, away from the numeric flags word.
    return trans(frame.other_same(subject)(0)(Refl()),counted)


def full_role_words(full: Memory,projected: Memory,owner: Nat,tuple_: Nat,
                    frame: HeaderPair[full,projected,owner,0],
                    roles: RoleValues(projected,owner,tuple_)) -> RoleValues(full,owner,tuple_):
    return Both(trans(frame.other_same(owner)(24)(Refl()),roles.left),
           Both(trans(frame.other_same(owner)(32)(Refl()),roles.right.left),
           Both(trans(frame.other_same(owner)(64)(Refl()),roles.right.right.left),
           Both(trans(frame.other_same(owner)(80)(Refl()),roles.right.right.right.left),
                trans(frame.other_same(owner)(88)(Refl()),roles.right.right.right.right)))))


def caller_owners_unchanged(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                            heap: Heap,words: List[PointerWord],
                            prior: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                            fresh: Fresh(n),header: Eq[n.heap(tuple_)(0),Count(nonneg(heap.counts(tuple_)))]) -> Eq[
    allocated_capture_heap(n,heap,tuple_).owners(tuple_),heap.owners(tuple_)]:
    # Allocation was of a distinct function. The subsequent capture adds
    # a counted edge, not an external owner of the supplied tuple.
    return trans(prior.owned.publication.owners_unchanged(tuple_),
        tuple_owner_after_alloc(n,heap,tuple_,fresh,header))


def path_from_function(model: Heap,owner: Nat,tuple_: Nat,one: Eq[model.owners(owner),1],
                       edge: Member[Ref(owner,tuple_),model.edges]) -> Reach[model,tuple_]:
    # This path uses the *new function's* external owner and its field,
    # independently of the caller's pre-existing owner of the tuple.
    return Through(owner,Owned(rewrite(one,Refl())),edge)


class FullOwnedLexical[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                       heap: Heap,words: List[PointerWord]](Data):
    pass


@dataclass(frozen=True)
class JoinedFullCut[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                    heap: Heap,words: List[PointerWord]](FullOwnedLexical[w,h,m,n,entry,tuple_,name,heap,words]):
    # pair.full_execution returns exactly this full post and lexical cut;
    # prior.owned.sound is Sound of exactly the allocated_capture_heap below.
    pair: FullLexicalPair[w,h,m,n,entry,tuple_,name,heap.counts(tuple_),words]
    prior: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words]
    aligned: Eq[pair.projected.reached.post,prior.owned.fields.source.reached.post]
    full_to_owned: HeaderPair[pair.full.reached.post,prior.owned.fields.source.reached.post,n.next,0]
    func_count: Eq[cell(pair.full.reached.post,At(n.next,0),0),Count(nonneg(allocated_capture_heap(n,heap,tuple_).counts(n.next)))]
    tuple_count: Eq[cell(pair.full.reached.post,At(tuple_,0),0),Count(nonneg(allocated_capture_heap(n,heap,tuple_).counts(tuple_)))]
    tuple_increment: Eq[cell(pair.full.reached.post,At(tuple_,0),0),Count(nonneg(heap.counts(tuple_))+nonneg(1))]
    func_tag: Eq[cell(pair.full.reached.post,At(n.next,8),0),Count(nonneg(9))]
    roles: RoleValues(pair.full.reached.post,n.next,tuple_)
    caller_same: Eq[allocated_capture_heap(n,heap,tuple_).owners(tuple_),heap.owners(tuple_)]
    counted_path: Reach[allocated_capture_heap(n,heap,tuple_),tuple_]


def pack_aligned_cut(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                     heap: Heap,words: List[PointerWord],
                     pair: FullLexicalPair[w,h,m,n,entry,tuple_,name,heap.counts(tuple_),words],
                     prior: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                     aligned: Eq[pair.projected.reached.post,prior.owned.fields.source.reached.post],
                     frame: HeaderPair[pair.full.reached.post,prior.owned.fields.source.reached.post,n.next,0],
                     caller_same: Eq[allocated_capture_heap(n,heap,tuple_).owners(tuple_),heap.owners(tuple_)]) -> FullOwnedLexical[
    w,h,m,n,entry,tuple_,name,heap,words]:
    return JoinedFullCut(pair,prior,aligned,frame,
        full_count_word(pair.full.reached.post,prior.owned.fields.source.reached.post,n.next,n.next,
            allocated_capture_heap(n,heap,tuple_),frame,prior.owned.function_actual_count),
        full_count_word(pair.full.reached.post,prior.owned.fields.source.reached.post,n.next,tuple_,
            allocated_capture_heap(n,heap,tuple_),frame,prior.owned.actual_count),
        trans(frame.other_same(tuple_)(0)(Refl()),prior.owned.fields.tuple_header),
        trans(frame.other_same(n.next)(8)(Refl()),prior.owned.fields.function_tag),
        full_role_words(pair.full.reached.post,prior.owned.fields.source.reached.post,n.next,tuple_,frame,prior.owned.role_words),
        caller_same,path_from_function(allocated_capture_heap(n,heap,tuple_),n.next,tuple_,
            prior.owned.function_owner,prior.owned.publication.added_edge))


def join_aligned_cut(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                     heap: Heap,words: List[PointerWord],
                     pair: FullLexicalPair[w,h,m,n,entry,tuple_,name,heap.counts(tuple_),words],
                     prior: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                     aligned: Eq[pair.projected.reached.post,prior.owned.fields.source.reached.post],
                     caller_same: Eq[allocated_capture_heap(n,heap,tuple_).owners(tuple_),heap.owners(tuple_)]) -> FullOwnedLexical[
    w,h,m,n,entry,tuple_,name,heap,words]:
    return pack_aligned_cut(w,h,m,n,entry,tuple_,name,heap,words,pair,prior,aligned,
        transport_pair(pair.full.reached.post,pair.projected.reached.post,pair.full.reached.post,
            prior.owned.fields.source.reached.post,n.next,0,Refl(),aligned,pair.relation),caller_same)


def join_actual_cuts(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                     heap: Heap,words: List[PointerWord],
                     pair: FullLexicalPair[w,h,m,n,entry,tuple_,name,heap.counts(tuple_),words],
                     prior: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                     fresh: Fresh(n),header: Eq[n.heap(tuple_)(0),Count(nonneg(heap.counts(tuple_)))]) -> FullOwnedLexical[
    w,h,m,n,entry,tuple_,name,heap,words]:
    return join_aligned_cut(w,h,m,n,entry,tuple_,name,heap,words,pair,prior,
        projected_posts_agree(w,h,m,n,entry,tuple_,name,heap,words,pair,prior),
        caller_owners_unchanged(w,h,m,n,entry,tuple_,name,heap,words,prior,fresh,header))


def actual_full_supplied_lexical_owned(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,
                                       entry_present: Eq[is_null(entry),False],gate_result: Eq[h.gate(m),n],
                                       room: Eq[w.room(n.next),True],no_log: Eq[n.globals(16),Count(nonneg(0))],
                                       frozen: Eq[n.globals(17),Count(nonneg(1))],no_debug: Eq[n.globals(18),Count(nonneg(0))],
                                       no_retired: Eq[n.globals(19),Link(Null())],initialized: Eq[n.globals(20),Count(nonneg(1))],
                                       selected: Eq[n.globals(21),Count(nonneg(0))],atomic_on: Eq[n.globals(22),Count(nonneg(1))],
                                       published: Eq[h.publish(At(n.next,0)),nonneg(1)],fresh: Fresh(n),
                                       tag: Eq[n.heap(tuple_)(8),Count(nonneg(7))],flags: Eq[n.heap(tuple_)(12),State(disabled())],
                                       header: Eq[n.heap(tuple_)(0),Count(nonneg(heap.counts(tuple_)))],positive: Eq[0<heap.counts(tuple_),True],
                                       fits: Eq[nonneg(heap.counts(tuple_))+nonneg(1)<=nonneg(9223372036854775807),True],
                                       old_sound: Sound[heap],old_tuple_live: Eq[heap.live(tuple_),True],new: Eq[heap.live(n.next),False],
                                       no_owner: Eq[heap.owners(n.next),0],no_count: Eq[heap.counts(n.next),0],caller_owned: Eq[1<=heap.owners(tuple_),True],
                                       words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)]) -> FullOwnedLexical[
    w,h,m,n,entry,tuple_,name,heap,words]:
    return join_actual_cuts(w,h,m,n,entry,tuple_,name,heap,words,
        actual_full_lexical_pair(w,h,m,n,entry,tuple_,name,heap.counts(tuple_),entry_present,gate_result,room,
            no_log,frozen,no_debug,no_retired,initialized,selected,atomic_on,published,fresh,tag,flags,header,positive,fits,words,plan),
        actual_supplied_lexical_owned(w,h,m,n,entry,tuple_,name,heap,entry_present,gate_result,room,no_log,frozen,no_debug,
            no_retired,initialized,selected,atomic_on,published,fresh,tag,flags,header,positive,fits,old_sound,old_tuple_live,
            new,no_owner,no_count,caller_owned,words,plan),fresh,header)


def full_capture_edge(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                      heap: Heap,words: List[PointerWord],cut: FullOwnedLexical[w,h,m,n,entry,tuple_,name,heap,words]) -> And[
    Eq[cell(cut.pair.full.reached.post,At(n.next,64),0),Link(At(tuple_,0))],
    And[Member[Field(At(n.next,64),nonneg(1)),func_whole(n.next)],
        Member[Ref(n.next,tuple_),allocated_capture_heap(n,heap,tuple_).edges]]]:
    # The physical full-view word, actual visitor role, and counted edge
    # all name the same function and the same previously supplied tuple.
    return Both(cut.roles.right.right.left,
        Both(cut.prior.owned.publication.visitor_field,cut.prior.owned.publication.added_edge))


def capture_is_locally_live(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                            heap: Heap,words: List[PointerWord],cut: FullOwnedLexical[w,h,m,n,entry,tuple_,name,heap,words]) -> Eq[
    allocated_capture_heap(n,heap,tuple_).live(tuple_),True]:
    return named_is_live(allocated_capture_heap(n,heap,tuple_),tuple_,cut.counted_path,cut.prior.owned.sound)
