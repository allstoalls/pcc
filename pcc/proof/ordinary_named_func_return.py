"""Ordinary named FUNC return with the actual positive registration action.

This joins the checked full lexical prefix and selected registration cut.
The input is the existing proved B2 cut and initialized tracking prestate;
the tracking result is derived, not supplied by a caller. Only the stable
exclusive supplied-capture, no-self path is admitted. Not a proof of census,
concurrent collection, or all constructor branches.
"""
from __future__ import annotations

from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_refinement import step
from pcc.proof.full_func_lexical_ownership import FullOwnedLexical
from pcc.proof.full_func_lexical_prefix_source import actual_full_lexical_prefix
from pcc.proof.func_capture_words import PointerWord
from pcc.proof.func_lexical_return import ordinary_suffix_once
from pcc.proof.func_lexical_return_source import func_return_suffix
from pcc.proof.func_capture_reached_ownership import allocated_capture_heap
from pcc.proof.heap_safety import Heap
from pcc.proof.full_func_header_alloc_source import full_flags_offset
from pcc.proof.full_header_prefix_frames import reverse_neq
from pcc.proof.memory import At, Cell, Count, Done, Link, Memory, Null, Out, Ptr, World, bind, cell, same_ptr
from pcc.proof.ordinary_func_tracking import OrdinaryInput, after_actual_owned_cut, headed, registered
from pcc.proof.ordinary_func_tracking_source import full_with_tracking, ordinary_positive_func_track
from pcc.proof.prelude import And, Both, Eq, List, Refl, trans
from pcc.proof.root_transfer import put_away
from pcc.proof.runtime import Nat, nonneg
from pcc.proof.tracking_young_note import combined_other_block


def ordinary_full_named_return(w: World,h: Host,m: Memory,entry: Ptr,captures_tuple: Ptr,name: Ptr) -> Out[Ptr]:
    # The existing source-checked public named wrapper, with the checked
    # full-word prefix and actual ordinary registration substituted.
    return bind(actual_full_lexical_prefix(w,h,m,entry,captures_tuple,name),lambda n: lambda cut:
        func_return_suffix(w,lambda before:lambda obj:ordinary_positive_func_track(w,before,obj),
                           n,cut.owner,cut.values.captures,cut.values.made,Null()))


def actual_named_return(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
        heap: Heap,words: List[PointerWord],cut: FullOwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
        d: Nat,first: Nat,chunk: Nat,k: Nat,old: Ptr,
        before: OrdinaryInput[cut.pair.full.reached.post,n.next,d,first,chunk,k,old]) -> Eq[
        ordinary_full_named_return(w,h,m,entry,At(tuple_,0),name),
        Done(registered(cut.pair.full.reached.post,n.next,d,chunk,k),At(n.next,0))]:
    return step(cut.pair.full_execution,
        ordinary_suffix_once(w,lambda m:lambda obj:ordinary_positive_func_track(w,m,obj),
            cut.pair.full.reached.post,n.next,tuple_,registered(cut.pair.full.reached.post,n.next,d,chunk,k),
            after_actual_owned_cut(w,h,m,n,entry,tuple_,name,heap,words,cut,d,first,chunk,k,old,before)))

def registration_frame(m: Memory,owner: Nat,d: Nat,chunk: Nat,k: Nat,b: Nat,o: Nat,
        block_apart: Eq[b==chunk,False],
        header_apart: Eq[same_ptr(At(b,o),At(owner,full_flags_offset())),False]) -> Eq[
        cell(registered(m,owner,d,chunk,k),At(b,o),0),cell(m,At(b,o),0)]:
    # Actual registration only modifies the flags word, a global count,
    # and the selected log chunk. No other object word is changed.
    return trans(combined_other_block(headed(m,owner),d,chunk,k,owner,b,o,block_apart),
        put_away(m,owner,full_flags_offset(),Count(nonneg(full_with_tracking(0))),b,o,header_apart))


def registered_capture_and_count(m: Memory,owner: Nat,d: Nat,chunk: Nat,k: Nat,tuple_: Nat,count: Nat,
        apart: Eq[chunk==owner,False],
        capture: Eq[cell(m,At(owner,64),0),Link(At(tuple_,0))],
        live_count: Eq[cell(m,At(owner,0),0),Count(nonneg(count))]) -> And[
        Eq[cell(registered(m,owner,d,chunk,k),At(owner,64),0),Link(At(tuple_,0))],
        Eq[cell(registered(m,owner,d,chunk,k),At(owner,0),0),Count(nonneg(count))]]:
    return Both(trans(registration_frame(m,owner,d,chunk,k,owner,64,reverse_neq(chunk,owner,apart),Refl()),capture),
        trans(registration_frame(m,owner,d,chunk,k,owner,0,reverse_neq(chunk,owner,apart),Refl()),live_count))


def actual_registered_capture_and_count(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
        heap: Heap,words: List[PointerWord],cut: FullOwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
        d: Nat,first: Nat,chunk: Nat,k: Nat,old: Ptr,
        before: OrdinaryInput[cut.pair.full.reached.post,n.next,d,first,chunk,k,old]) -> And[
        Eq[cell(registered(cut.pair.full.reached.post,n.next,d,chunk,k),At(n.next,64),0),Link(At(tuple_,0))],
        Eq[cell(registered(cut.pair.full.reached.post,n.next,d,chunk,k),At(n.next,0),0),
           Count(nonneg(allocated_capture_heap(n,heap,tuple_).counts(n.next)))]]:
    return registered_capture_and_count(cut.pair.full.reached.post,n.next,d,chunk,k,tuple_,
        allocated_capture_heap(n,heap,tuple_).counts(n.next),before.chunk_apart,cut.roles.right.right.left,cut.func_count)
