"""Selected successful first-node materialization with actual direct index.

The pool has already supplied distinct valid storage, a bounded shard and
a stable allocator side address, and the stopped-world table is owned.
The first node or new list head is published, and the prior head backlink
is updated on the nonempty branch. This is a concrete index/list publication
bridge, not pool, radix, hash, full census, or sweep correctness.
"""
from __future__ import annotations

from pcc.proof.collector_boolean import and_right_false
from pcc.proof.collector_refinement import and_left_false
from pcc.proof.collector_refinement import branch, no_flags, reads_ptr, step, stored
from pcc.proof.materialized_node_words import (
    Writable, fields_written, fields_keep_global, fields_keep_offset,
    other_block_fields, own_field_result, ready_after_other_block,
    rest_after_write, reverse_neq, written_fields,
)
from pcc.proof.materialized_node_source import actual_materialize_after_pool, actual_new_node_publish, node_fields
from pcc.proof.memory import At, Cell, Count, Done, Global, Link, Memory, Null, Ptr, State, bind, cell, put, same_kind
from pcc.proof.prelude import And, Both, Eq, Refl, Tt, cong, trans
from pcc.proof.primary_side_index import insert_empty_side, published
from pcc.proof.primary_side_index_source import actual_side_find
from pcc.proof.root_transfer import put_away, put_here, stores_link
from pcc.proof.runtime import Nat, nonneg


def sharded(m: Memory,n: Nat,s: Nat) -> Memory:
    return put(m,At(n,20),0,Count(nonneg(s)))


def indexed(m: Memory,n: Nat,s: Nat,b: Nat,o: Nat) -> Memory:
    return published(sharded(m,n,s),b,o,n)


def initialized(m: Memory,obj: Nat,n: Nat) -> Memory:
    return written_fields(m,n,node_fields(obj))


def first_linked(m: Memory,obj: Nat,n: Nat) -> Memory:
    return put(initialized(m,obj,n),At(n,32),0,Link(Null()))


def first_published(m: Memory,obj: Nat,n: Nat) -> Memory:
    return put(first_linked(m,obj,n),Global(6),0,Link(At(n,0)))


def first_result(m: Memory,obj: Nat,n: Nat,ready: Writable[m,n,node_fields(obj)],
        next_room: Eq[same_kind(cell(m,At(n,32),0),Link(Null())),True],
        empty_head: Eq[cell(m,Global(6),0),Link(Null())]) -> Eq[
        actual_new_node_publish(m,obj,n),Done(first_published(m,obj,n),nonneg(1))]:
    return step(fields_written(m,n,node_fields(obj),ready,Refl()),
        step(reads_ptr(initialized(m,obj,n),Global(6),0,Null(),
            trans(fields_keep_global(m,n,node_fields(obj),6),empty_head)),
        step(branch(trans(cong(lambda old:same_kind(old,Link(Null())),
            fields_keep_offset(m,n,node_fields(obj),32,Refl())),next_room),Refl()),
        step(stores_link(first_linked(m,obj,n),Global(6),Null(),At(n,0),
            trans(fields_keep_global(m,n,node_fields(obj),6),empty_head)),Refl()))))


def side_after_shard(m: Memory,n: Nat,s: Nat,b: Nat,o: Nat,
        apart: Eq[b==n,False]) -> Eq[cell(sharded(m,n,s),At(b,o),0),cell(m,At(b,o),0)]:
    return put_away(m,n,20,Count(nonneg(s)),b,o,and_right_false(o==20,b==n,apart))


def indexed_ready(m: Memory,obj: Nat,n: Nat,s: Nat,b: Nat,o: Nat,
        apart: Eq[b==n,False],ready: Writable[m,n,node_fields(obj)]) -> Writable[
        indexed(m,n,s,b,o),n,node_fields(obj)]:
    return ready_after_other_block(sharded(m,n,s),n,node_fields(obj),b,o,Link(At(n,0)),
        rest_after_write(m,n,20,Count(nonneg(s)),node_fields(obj),ready,Refl()),
        reverse_neq(b,n,apart))


def indexed_next(m: Memory,n: Nat,s: Nat,b: Nat,o: Nat,apart: Eq[b==n,False]) -> Eq[
        cell(indexed(m,n,s,b,o),At(n,32),0),cell(m,At(n,32),0)]:
    return trans(put_away(sharded(m,n,s),b,o,Link(At(n,0)),n,32,
        and_right_false(32==o,n==b,reverse_neq(b,n,apart))),
        put_away(m,n,20,Count(nonneg(s)),n,32,Refl()))


def actual_first_node(m: Memory,obj: Nat,n: Nat,s: Nat,b: Nat,o: Nat,
        bound: Eq[s<32,True],apart: Eq[b==n,False],shard_room: Eq[same_kind(cell(m,At(n,20),0),Count(nonneg(s))),True],
        empty: Eq[cell(m,At(b,o),0),Link(Null())],
        ready: Writable[m,n,node_fields(obj)],
        next_room: Eq[same_kind(cell(m,At(n,32),0),Link(Null())),True],
        empty_head: Eq[cell(m,Global(6),0),Link(Null())]) -> Eq[
        actual_materialize_after_pool(m,obj,n,s,At(b,o)),
        Done(first_published(indexed(m,n,s,b,o),obj,n),nonneg(1))]:
    return branch(bound,step(branch(shard_room,Refl()),
        step(insert_empty_side(sharded(m,n,s),obj,n,b,o,trans(side_after_shard(m,n,s,b,o,apart),empty)),
            first_result(indexed(m,n,s,b,o),obj,n,indexed_ready(m,obj,n,s,b,o,apart,ready),
                trans(cong(lambda old:same_kind(old,Link(Null())),indexed_next(m,n,s,b,o,apart)),next_room),
                empty_head))))


def materialized_side(m: Memory,obj: Nat,n: Nat,s: Nat,b: Nat,o: Nat,
        apart: Eq[b==n,False]) -> Eq[
        cell(first_published(indexed(m,n,s,b,o),obj,n),At(b,o),0),Link(At(n,0))]:
    return trans(put_away(initialized(indexed(m,n,s,b,o),obj,n),n,32,Link(Null()),b,o,
                          and_right_false(o==32,b==n,apart)),
        trans(other_block_fields(indexed(m,n,s,b,o),n,node_fields(obj),b,o,apart),
            put_here(sharded(m,n,s),b,o,Link(At(n,0)))))


def materialized_find(m: Memory,obj: Nat,n: Nat,s: Nat,b: Nat,o: Nat,
        apart: Eq[b==n,False]) -> Eq[
        actual_side_find(first_published(indexed(m,n,s,b,o),obj,n),At(b,o)),
        Done(first_published(indexed(m,n,s,b,o),obj,n),At(n,0))]:
    return reads_ptr(first_published(indexed(m,n,s,b,o),obj,n),At(b,o),0,At(n,0),
        materialized_side(m,obj,n,s,b,o,apart))


def materialized_head(m: Memory,obj: Nat,n: Nat) -> Eq[
        cell(first_published(m,obj,n),Global(6),0),Link(At(n,0))]:
    return Refl()


def materialized_object(m: Memory,obj: Nat,n: Nat) -> Eq[
        cell(first_published(m,obj,n),At(n,0),0),Link(At(obj,0))]:
    return trans(put_away(initialized(m,obj,n),n,32,Link(Null()),n,0,Refl()),
        own_field_result(m,n,node_fields(obj),0))


def materialized_next(m: Memory,obj: Nat,n: Nat) -> Eq[
        cell(first_published(m,obj,n),At(n,32),0),Link(Null())]:
    return put_here(initialized(m,obj,n),n,32,Link(Null()))


def linked_before(m: Memory,obj: Nat,n: Nat,old: Nat) -> Memory:
    return put(initialized(m,obj,n),At(n,32),0,Link(At(old,0)))


def joined_before(m: Memory,obj: Nat,n: Nat,old: Nat) -> Memory:
    return put(linked_before(m,obj,n,old),At(old,24),0,Link(At(n,0)))


def prepended(m: Memory,obj: Nat,n: Nat,old: Nat) -> Memory:
    return put(joined_before(m,obj,n,old),Global(6),0,Link(At(n,0)))


def old_prev_for_join(m: Memory,obj: Nat,n: Nat,old: Nat,
        apart: Eq[old==n,False],prev: Eq[cell(m,At(old,24),0),Link(Null())]) -> Eq[
        cell(linked_before(m,obj,n,old),At(old,24),0),Link(Null())]:
    return trans(put_away(initialized(m,obj,n),n,32,Link(At(old,0)),old,24,Refl()),
        trans(other_block_fields(m,n,node_fields(obj),old,24,apart),prev))


def prepend_result(m: Memory,obj: Nat,n: Nat,old: Nat,apart: Eq[old==n,False],
        ready: Writable[m,n,node_fields(obj)],
        next_room: Eq[same_kind(cell(m,At(n,32),0),Link(At(old,0))),True],
        prior_head: Eq[cell(m,Global(6),0),Link(At(old,0))],
        old_prev: Eq[cell(m,At(old,24),0),Link(Null())]) -> Eq[
        actual_new_node_publish(m,obj,n),Done(prepended(m,obj,n,old),nonneg(1))]:
    return step(fields_written(m,n,node_fields(obj),ready,Refl()),
        step(reads_ptr(initialized(m,obj,n),Global(6),0,At(old,0),
            trans(fields_keep_global(m,n,node_fields(obj),6),prior_head)),
        step(branch(trans(cong(lambda before:same_kind(before,Link(At(old,0))),
            fields_keep_offset(m,n,node_fields(obj),32,Refl())),next_room),Refl()),
        step(cong(lambda before:stored(linked_before(m,obj,n,old),At(old,0),24,Link(At(n,0)),before),
            old_prev_for_join(m,obj,n,old,apart,old_prev)),
        step(stores_link(joined_before(m,obj,n,old),Global(6),At(old,0),At(n,0),
            trans(fields_keep_global(m,n,node_fields(obj),6),prior_head)),Refl())))))


def indexed_old_prev(m: Memory,n: Nat,s: Nat,b: Nat,o: Nat,old: Nat,
        old_apart: Eq[old==n,False],side_apart: Eq[old==b,False],
        prev: Eq[cell(m,At(old,24),0),Link(Null())]) -> Eq[
        cell(indexed(m,n,s,b,o),At(old,24),0),Link(Null())]:
    return trans(put_away(sharded(m,n,s),b,o,Link(At(n,0)),old,24,
        and_right_false(24==o,old==b,side_apart)),
        trans(put_away(m,n,20,Count(nonneg(s)),old,24,
            and_right_false(24==20,old==n,old_apart)),prev))


def actual_prepend_node(m: Memory,obj: Nat,n: Nat,s: Nat,b: Nat,o: Nat,old: Nat,
        bound: Eq[s<32,True],apart: Eq[b==n,False],old_apart: Eq[old==n,False],side_apart: Eq[old==b,False],
        shard_room: Eq[same_kind(cell(m,At(n,20),0),Count(nonneg(s))),True],
        empty: Eq[cell(m,At(b,o),0),Link(Null())],
        ready: Writable[m,n,node_fields(obj)],
        next_room: Eq[same_kind(cell(m,At(n,32),0),Link(At(old,0))),True],
        prior_head: Eq[cell(m,Global(6),0),Link(At(old,0))],
        prev: Eq[cell(m,At(old,24),0),Link(Null())]) -> Eq[
        actual_materialize_after_pool(m,obj,n,s,At(b,o)),
        Done(prepended(indexed(m,n,s,b,o),obj,n,old),nonneg(1))]:
    return branch(bound,step(branch(shard_room,Refl()),
        step(insert_empty_side(sharded(m,n,s),obj,n,b,o,trans(side_after_shard(m,n,s,b,o,apart),empty)),
            prepend_result(indexed(m,n,s,b,o),obj,n,old,old_apart,indexed_ready(m,obj,n,s,b,o,apart,ready),
                trans(cong(lambda before:same_kind(before,Link(At(old,0))),indexed_next(m,n,s,b,o,apart)),next_room),
                prior_head,indexed_old_prev(m,n,s,b,o,old,old_apart,side_apart,prev)))))


def prepend_side(m: Memory,obj: Nat,n: Nat,s: Nat,b: Nat,o: Nat,old: Nat,
        apart: Eq[b==n,False],side_apart: Eq[old==b,False]) -> Eq[
        cell(prepended(indexed(m,n,s,b,o),obj,n,old),At(b,o),0),Link(At(n,0))]:
    return trans(put_away(linked_before(indexed(m,n,s,b,o),obj,n,old),old,24,Link(At(n,0)),b,o,
                          and_right_false(o==24,b==old,reverse_neq(old,b,side_apart))),
        trans(put_away(initialized(indexed(m,n,s,b,o),obj,n),n,32,Link(At(old,0)),b,o,
                       and_right_false(o==32,b==n,apart)),
        trans(other_block_fields(indexed(m,n,s,b,o),n,node_fields(obj),b,o,apart),
            put_here(sharded(m,n,s),b,o,Link(At(n,0))))))


def prepend_find(m: Memory,obj: Nat,n: Nat,s: Nat,b: Nat,o: Nat,old: Nat,
        apart: Eq[b==n,False],side_apart: Eq[old==b,False]) -> Eq[
        actual_side_find(prepended(indexed(m,n,s,b,o),obj,n,old),At(b,o)),
        Done(prepended(indexed(m,n,s,b,o),obj,n,old),At(n,0))]:
    return reads_ptr(prepended(indexed(m,n,s,b,o),obj,n,old),At(b,o),0,At(n,0),
        prepend_side(m,obj,n,s,b,o,old,apart,side_apart))


def prepend_head_word(m: Memory,obj: Nat,n: Nat,old: Nat) -> Eq[
        cell(prepended(m,obj,n,old),Global(6),0),Link(At(n,0))]:
    return Refl()


def prepend_object_word(m: Memory,obj: Nat,n: Nat,old: Nat) -> Eq[
        cell(prepended(m,obj,n,old),At(n,0),0),Link(At(obj,0))]:
    return trans(put_away(linked_before(m,obj,n,old),old,24,Link(At(n,0)),n,0,Refl()),
        trans(put_away(initialized(m,obj,n),n,32,Link(At(old,0)),n,0,Refl()),
            own_field_result(m,n,node_fields(obj),0)))


def prepend_next_word(m: Memory,obj: Nat,n: Nat,old: Nat) -> Eq[
        cell(prepended(m,obj,n,old),At(n,32),0),Link(At(old,0))]:
    return trans(put_away(linked_before(m,obj,n,old),old,24,Link(At(n,0)),n,32,Refl()),
        put_here(initialized(m,obj,n),n,32,Link(At(old,0))))


def prepend_previous_head_word(m: Memory,obj: Nat,n: Nat,old: Nat) -> Eq[
        cell(prepended(m,obj,n,old),At(old,24),0),Link(At(n,0))]:
    return put_here(linked_before(m,obj,n,old),old,24,Link(At(n,0)))


def actual_first_then_find(m: Memory,obj: Nat,n: Nat,s: Nat,b: Nat,o: Nat,
        bound: Eq[s<32,True],apart: Eq[b==n,False],shard_room: Eq[same_kind(cell(m,At(n,20),0),Count(nonneg(s))),True],
        empty: Eq[cell(m,At(b,o),0),Link(Null())],ready: Writable[m,n,node_fields(obj)],
        next_room: Eq[same_kind(cell(m,At(n,32),0),Link(Null())),True],
        empty_head: Eq[cell(m,Global(6),0),Link(Null())]) -> Eq[
        bind(actual_materialize_after_pool(m,obj,n,s,At(b,o)),lambda p:lambda _:actual_side_find(p,At(b,o))),
        Done(first_published(indexed(m,n,s,b,o),obj,n),At(n,0))]:
    return step(actual_first_node(m,obj,n,s,b,o,bound,apart,shard_room,empty,ready,next_room,empty_head),
        materialized_find(m,obj,n,s,b,o,apart))


def actual_prepend_then_find(m: Memory,obj: Nat,n: Nat,s: Nat,b: Nat,o: Nat,old: Nat,
        bound: Eq[s<32,True],apart: Eq[b==n,False],old_apart: Eq[old==n,False],side_apart: Eq[old==b,False],
        shard_room: Eq[same_kind(cell(m,At(n,20),0),Count(nonneg(s))),True],
        empty: Eq[cell(m,At(b,o),0),Link(Null())],ready: Writable[m,n,node_fields(obj)],
        next_room: Eq[same_kind(cell(m,At(n,32),0),Link(At(old,0))),True],
        prior_head: Eq[cell(m,Global(6),0),Link(At(old,0))],
        prev: Eq[cell(m,At(old,24),0),Link(Null())]) -> Eq[
        bind(actual_materialize_after_pool(m,obj,n,s,At(b,o)),lambda p:lambda _:actual_side_find(p,At(b,o))),
        Done(prepended(indexed(m,n,s,b,o),obj,n,old),At(n,0))]:
    return step(actual_prepend_node(m,obj,n,s,b,o,old,bound,apart,old_apart,side_apart,
                    shard_room,empty,ready,next_room,prior_head,prev),
        prepend_find(m,obj,n,s,b,o,old,apart,side_apart))


def first_field_kept(m: Memory,obj: Nat,n: Nat,o: Nat,apart: Eq[o==32,False]) -> Eq[
        cell(first_published(m,obj,n),At(n,o),0),cell(initialized(m,obj,n),At(n,o),0)]:
    return put_away(initialized(m,obj,n),n,32,Link(Null()),n,o,and_left_false(o==32,n==n,apart))


def first_scratch_words(m: Memory,obj: Nat,n: Nat) -> And[
        Eq[cell(first_published(m,obj,n),At(n,8),0),Count(nonneg(0))],
        And[Eq[cell(first_published(m,obj,n),At(n,16),0),State(no_flags())],
            Eq[cell(first_published(m,obj,n),At(n,24),0),Link(Null())]]]:
    return Both(trans(first_field_kept(m,obj,n,8,Refl()),own_field_result(m,n,node_fields(obj),8)),
        Both(trans(first_field_kept(m,obj,n,16,Refl()),own_field_result(m,n,node_fields(obj),16)),
             trans(first_field_kept(m,obj,n,24,Refl()),own_field_result(m,n,node_fields(obj),24))))


def prepend_field_kept(m: Memory,obj: Nat,n: Nat,old: Nat,o: Nat,
        offset_apart: Eq[o==32,False],old_apart: Eq[old==n,False]) -> Eq[
        cell(prepended(m,obj,n,old),At(n,o),0),cell(initialized(m,obj,n),At(n,o),0)]:
    return trans(put_away(linked_before(m,obj,n,old),old,24,Link(At(n,0)),n,o,
        and_right_false(o==24,n==old,reverse_neq(old,n,old_apart))),
        put_away(initialized(m,obj,n),n,32,Link(At(old,0)),n,o,and_left_false(o==32,n==n,offset_apart)))


def prepend_scratch_words(m: Memory,obj: Nat,n: Nat,old: Nat,apart: Eq[old==n,False]) -> And[
        Eq[cell(prepended(m,obj,n,old),At(n,8),0),Count(nonneg(0))],
        And[Eq[cell(prepended(m,obj,n,old),At(n,16),0),State(no_flags())],
            Eq[cell(prepended(m,obj,n,old),At(n,24),0),Link(Null())]]]:
    return Both(trans(prepend_field_kept(m,obj,n,old,8,Refl(),apart),own_field_result(m,n,node_fields(obj),8)),
        Both(trans(prepend_field_kept(m,obj,n,old,16,Refl(),apart),own_field_result(m,n,node_fields(obj),16)),
             trans(prepend_field_kept(m,obj,n,old,24,Refl(),apart),own_field_result(m,n,node_fields(obj),24))))
