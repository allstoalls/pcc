"""Checked exact cell arithmetic and direct existing-side-index composition.

A descriptor's radix/base/address association and already-mapped array
are admitted premises. The projected source selects the quotient, rejects
a nonzero remainder, computes a unique in-array word, and uses the same
word for create and lookup in that stable existing-array branch.
"""
from __future__ import annotations

from pcc.proof.allocator_side_cell_source import admitted_cell, checked_quotient, existing_side_slot
from pcc.proof.arithmetic import monus_back, mul_comm, nat_eq_of_eq
from pcc.proof.collector_refinement import and_left_false, differ, true_is_false
from pcc.proof.memory import At, Count, Done, Fault, Global, Link, Memory, Null, Out, Ptr, bind, cell, same_kind, same_ptr
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Empty, Eq, Just, Maybe, Nothing, Refl, cong, monus, sym, trans
from pcc.proof.primary_side_index import insert_then_find, published
from pcc.proof.primary_side_index_source import actual_side_find, actual_side_insert
from pcc.proof.runtime import Nat, linear, nonneg, rewrite
from pcc.proof.materialized_node import actual_first_then_find, actual_prepend_then_find, first_published, indexed, prepended
from pcc.proof.materialized_node_source import actual_materialize_after_pool, node_fields
from pcc.proof.materialized_node_words import Writable


def exact_carve(stride: Nat,prefix: Nat,offset: Nat,k: Nat,
        exact: Eq[offset,prefix+k*stride]) -> Eq[monus(offset,prefix),k*stride]:
    return linear(monus_back(offset,prefix,linear(exact)),exact)


def exact_quotient(stride: Nat,prefix: Nat,offset: Nat,k: Nat,
        positive: Eq[0<stride,True],exact: Eq[offset,prefix+k*stride]) -> Eq[
        monus(offset,prefix)//stride,k]:
    return division_unique(monus(offset,prefix),stride,k,0,
        linear(exact_carve(stride,prefix,offset,k,exact),mul_comm(k,stride)),positive,positive).left


def admitted_guards(stride: Nat,count: Nat,prefix: Nat,offset: Nat,
        positive: Eq[0<stride,True],count_positive: Eq[0<count,True],
        valid_prefix: Eq[prefix==48 or prefix==32,True],lower: Eq[offset<prefix,False],
        inside: Eq[offset<65536,True]) -> Eq[
        admitted_cell(stride,count,prefix,offset),
        checked_quotient(stride,count,monus(offset,prefix),monus(offset,prefix)//stride)]:
    return rewrite(count_positive,rewrite(positive,rewrite(valid_prefix,rewrite(lower,rewrite(inside,Refl())))))


def admitted_exact(stride: Nat,count: Nat,prefix: Nat,offset: Nat,k: Nat,
        positive: Eq[0<stride,True],valid_prefix: Eq[prefix==48 or prefix==32,True],
        inside: Eq[offset<65536,True],index_room: Eq[k<count,True],
        exact: Eq[offset,prefix+k*stride]) -> Eq[admitted_cell(stride,count,prefix,offset),Just(k)]:
    selected: Eq[checked_quotient(stride,count,monus(offset,prefix),k),Just(k)] = rewrite(
        nat_eq_of_eq(k*stride,monus(offset,prefix),sym(exact_carve(stride,prefix,offset,k,exact))),
        rewrite(index_room,Refl()))
    return trans(admitted_guards(stride,count,prefix,offset,positive,linear(index_room),valid_prefix,linear(exact),inside),
        trans(cong(lambda index:checked_quotient(stride,count,monus(offset,prefix),index),
            exact_quotient(stride,prefix,offset,k,positive,exact)),selected))


def interior_rejected(stride: Nat,count: Nat,prefix: Nat,offset: Nat,k: Nat,r: Nat,
        positive: Eq[0<stride,True],valid_prefix: Eq[prefix==48 or prefix==32,True],
        inside: Eq[offset<65536,True],count_positive: Eq[0<count,True],
        remainder_positive: Eq[0<r,True],small: Eq[r<stride,True],
        exact: Eq[offset,prefix+k*stride+r]) -> Eq[admitted_cell(stride,count,prefix,offset),Nothing()]:
    carve: Eq[monus(offset,prefix),k*stride+r] = linear(monus_back(offset,prefix,linear(exact)),exact)
    q: Eq[monus(offset,prefix)//stride,k] = division_unique(monus(offset,prefix),stride,k,r,
        linear(carve,mul_comm(k,stride)),small,positive).left
    mismatch: Eq[k*stride==monus(offset,prefix),False] = differ(k*stride,monus(offset,prefix),
        lambda e:linear(e,carve,remainder_positive))
    selected: Eq[checked_quotient(stride,count,monus(offset,prefix),k),Nothing()] = rewrite(mismatch,Refl())
    return trans(admitted_guards(stride,count,prefix,offset,positive,count_positive,valid_prefix,linear(exact),inside),
        trans(cong(lambda index:checked_quotient(stride,count,monus(offset,prefix),index),q),selected))


def exact_side_slot(stride: Nat,count: Nat,prefix: Nat,offset: Nat,k: Nat,b: Nat,start: Nat,create: Nat,
        positive: Eq[0<stride,True],valid_prefix: Eq[prefix==48 or prefix==32,True],
        inside: Eq[offset<65536,True],index_room: Eq[k<count,True],
        exact: Eq[offset,prefix+k*stride]) -> Eq[
        existing_side_slot(stride,count,prefix,offset,b,start,create),Just(At(b,start+k*8))]:
    return rewrite(admitted_exact(stride,count,prefix,offset,k,positive,valid_prefix,inside,index_room,exact),Refl())


def stable_create_lookup(stride: Nat,count: Nat,prefix: Nat,offset: Nat,b: Nat,start: Nat) -> Eq[
        existing_side_slot(stride,count,prefix,offset,b,start,1),
        existing_side_slot(stride,count,prefix,offset,b,start,0)]:
    return Refl()


def inside_side_array(start: Nat,k: Nat,count: Nat,room: Eq[k<count,True],
        address_bound: Eq[start+count*8<=9223372036854775807,True]) -> Eq[
        start+k*8+8<=9223372036854775807,True]:
    return linear(room,address_bound)


def contradict_equal(i: Nat,j: Nat,apart: Eq[i==j,False],same: Eq[i,j]) -> Empty:
    return true_is_false(i==j,nat_eq_of_eq(i,j,same),apart)


def distinct_side_words(b: Nat,start: Nat,i: Nat,j: Nat,apart: Eq[i==j,False]) -> Eq[
        same_ptr(At(b,start+i*8),At(b,start+j*8)),False]:
    diff: Eq[start+i*8==start+j*8,False] = differ(start+i*8,start+j*8,lambda same:
        contradict_equal(i,j,apart,linear(same)))
    return and_left_false(start+i*8==start+j*8,b==b,diff)




def find_resolved(m: Memory,slot: Maybe[Ptr]) -> Out[Ptr]:
    match slot:
        case Nothing():
            return Fault()
        case Just(p):
            return actual_side_find(m,p)


def actual_resolved_index_pair(m: Memory,obj: Nat,node: Nat,stride: Nat,count: Nat,prefix: Nat,
        offset: Nat,b: Nat,start: Nat) -> Out[Ptr]:
    match existing_side_slot(stride,count,prefix,offset,b,start,1):
        case Nothing():
            return Fault()
        case Just(p):
            return bind(actual_side_insert(m,At(obj,0),At(node,0),p),lambda n:lambda _:
                find_resolved(n,existing_side_slot(stride,count,prefix,offset,b,start,0)))


def resolved_exact_insert_find(m: Memory,obj: Nat,node: Nat,stride: Nat,count: Nat,prefix: Nat,
        offset: Nat,k: Nat,b: Nat,start: Nat,
        positive: Eq[0<stride,True],valid_prefix: Eq[prefix==48 or prefix==32,True],
        inside: Eq[offset<65536,True],index_room: Eq[k<count,True],
        exact: Eq[offset,prefix+k*stride],
        empty: Eq[cell(m,At(b,start+k*8),0),Link(Null())]) -> Eq[
        actual_resolved_index_pair(m,obj,node,stride,count,prefix,offset,b,start),
        Done(published(m,b,start+k*8,node),At(node,0))]:
    return rewrite(exact_side_slot(stride,count,prefix,offset,k,b,start,1,
        positive,valid_prefix,inside,index_room,exact),
        rewrite(exact_side_slot(stride,count,prefix,offset,k,b,start,0,
            positive,valid_prefix,inside,index_room,exact),
            insert_then_find(m,obj,node,b,start+k*8,empty)))


def slot_fits_array(k: Nat,count: Nat,room: Eq[k<count,True]) -> Eq[k*8+8<=count*8,True]:
    return linear(room)


def actual_resolved_materialize_pair(m: Memory,obj: Nat,node: Nat,shard: Nat,
        stride: Nat,count: Nat,prefix: Nat,offset: Nat,b: Nat,start: Nat) -> Out[Ptr]:
    # The admitted stable descriptor/array premise permits resolving the
    # source's same two side addresses across the materialization.
    match existing_side_slot(stride,count,prefix,offset,b,start,1):
        case Nothing():
            return Fault()
        case Just(p):
            return bind(actual_materialize_after_pool(m,obj,node,shard,p),lambda n:lambda _:
                find_resolved(n,existing_side_slot(stride,count,prefix,offset,b,start,0)))


def resolved_first_materialize(m: Memory,obj: Nat,n: Nat,s: Nat,stride: Nat,count: Nat,prefix: Nat,
        offset: Nat,k: Nat,b: Nat,start: Nat,
        positive: Eq[0<stride,True],valid_prefix: Eq[prefix==48 or prefix==32,True],
        inside: Eq[offset<65536,True],index_room: Eq[k<count,True],exact: Eq[offset,prefix+k*stride],
        shard_bound: Eq[s<32,True],apart: Eq[b==n,False],
        shard_room: Eq[same_kind(cell(m,At(n,20),0),Count(nonneg(s))),True],
        empty: Eq[cell(m,At(b,start+k*8),0),Link(Null())],ready: Writable[m,n,node_fields(obj)],
        next_room: Eq[same_kind(cell(m,At(n,32),0),Link(Null())),True],
        empty_head: Eq[cell(m,Global(6),0),Link(Null())]) -> Eq[
        actual_resolved_materialize_pair(m,obj,n,s,stride,count,prefix,offset,b,start),
        Done(first_published(indexed(m,n,s,b,start+k*8),obj,n),At(n,0))]:
    return rewrite(exact_side_slot(stride,count,prefix,offset,k,b,start,1,positive,valid_prefix,inside,index_room,exact),
        rewrite(exact_side_slot(stride,count,prefix,offset,k,b,start,0,positive,valid_prefix,inside,index_room,exact),
            actual_first_then_find(m,obj,n,s,b,start+k*8,shard_bound,apart,shard_room,empty,ready,next_room,empty_head)))


def resolved_prepend_materialize(m: Memory,obj: Nat,n: Nat,s: Nat,stride: Nat,count: Nat,prefix: Nat,
        offset: Nat,k: Nat,b: Nat,start: Nat,old: Nat,
        positive: Eq[0<stride,True],valid_prefix: Eq[prefix==48 or prefix==32,True],
        inside: Eq[offset<65536,True],index_room: Eq[k<count,True],exact: Eq[offset,prefix+k*stride],
        shard_bound: Eq[s<32,True],apart: Eq[b==n,False],old_apart: Eq[old==n,False],side_apart: Eq[old==b,False],
        shard_room: Eq[same_kind(cell(m,At(n,20),0),Count(nonneg(s))),True],
        empty: Eq[cell(m,At(b,start+k*8),0),Link(Null())],ready: Writable[m,n,node_fields(obj)],
        next_room: Eq[same_kind(cell(m,At(n,32),0),Link(At(old,0))),True],
        prior_head: Eq[cell(m,Global(6),0),Link(At(old,0))],
        prev: Eq[cell(m,At(old,24),0),Link(Null())]) -> Eq[
        actual_resolved_materialize_pair(m,obj,n,s,stride,count,prefix,offset,b,start),
        Done(prepended(indexed(m,n,s,b,start+k*8),obj,n,old),At(n,0))]:
    return rewrite(exact_side_slot(stride,count,prefix,offset,k,b,start,1,positive,valid_prefix,inside,index_room,exact),
        rewrite(exact_side_slot(stride,count,prefix,offset,k,b,start,0,positive,valid_prefix,inside,index_room,exact),
            actual_prepend_then_find(m,obj,n,s,b,start+k*8,old,shard_bound,apart,old_apart,side_apart,
                shard_room,empty,ready,next_room,prior_head,prev)))
