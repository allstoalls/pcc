"""Counted ownership of the new one-allocation method representation.

The actual _new_method retains the callable before the fallible allocation,
publishes its reference into offset 64, retains the receiver and publishes
offset 80, then tracks the private object. A C-address method has no
callable reference. The source projection in kept_method_source fixes
which offsets are retained and which the scanner and deallocator visit.
This is the successful private-construction cut; caller liveness and
the allocation's fresh identity are explicit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,Cons,Nil
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collection import Ref,Edge
from pcc.proof.heap_safety import Heap,Run,Then,Stop,Sound,Acquire,Release,Allocate,Give,perform,run_good
from pcc.proof.gc_mutator_field_moves import retained_positive,raise_preserves_positive,field_insert
from pcc.proof.collector_counted_heap import longer
from pcc.proof.collector_refinement import look
from pcc.proof.prelude import Inl,Inr
from pcc.proof.kept_method_source import taken,visited,released


def retained_callable(h:Heap,callable_obj:Nat)->Heap:
    return perform(h,Acquire(callable_obj))


def born(h:Heap,method:Nat,callable_obj:Nat)->Heap:
    return perform(retained_callable(h,callable_obj),Allocate(method))


def callable_field(h:Heap,method:Nat,callable_obj:Nat)->Heap:
    return perform(born(h,method,callable_obj),Give(method,callable_obj))


def regular_method(h:Heap,method:Nat,callable_obj:Nat,receiver:Nat)->Heap:
    return perform(perform(callable_field(h,method,callable_obj),Acquire(receiver)),Give(method,receiver))


def address_method(h:Heap,method:Nat,receiver:Nat)->Heap:
    return perform(perform(perform(h,Allocate(method)),Acquire(receiver)),Give(method,receiver))


def allocated_live(h:Heap,method:Nat)->Eq[perform(h,Allocate(method)).live(method),True]:
    return rewrite(nat_eq_refl(method),Refl())


def allocation_keeps_live(h:Heap,method:Nat,receiver:Nat,live:Eq[h.live(receiver),True])->Eq[
        perform(h,Allocate(method)).live(receiver),True]:
    match look(method==receiver):
        case Inl(same):return rewrite(same,Refl())
        case Inr(other):return rewrite(other,live)


def regular_run(h:Heap,method:Nat,callable_obj:Nat,receiver:Nat,
        fresh:Eq[h.live(method),False],callee:Eq[h.live(callable_obj),True],
        self_live:Eq[h.live(receiver),True])->Run[h,regular_method(h,method,callable_obj,receiver)]:
    keep=retained_callable(h,callable_obj)
    made=born(h,method,callable_obj)
    field=callable_field(h,method,callable_obj)
    prefix:Run[h,field]=Then(Acquire(callable_obj),callee,Then(Allocate(method),fresh,
        Then(Give(method,callable_obj),Both(allocated_live(keep,method),
            raise_preserves_positive(keep.owners,method,callable_obj,retained_positive(h.owners,callable_obj))),Stop())))
    return longer(h,field,regular_method(h,method,callable_obj,receiver),prefix,
        field_insert(field,method,receiver,allocated_live(keep,method),allocation_keeps_live(keep,method,receiver,self_live)))


def address_run(h:Heap,method:Nat,receiver:Nat,fresh:Eq[h.live(method),False],
        self_live:Eq[h.live(receiver),True])->Run[h,address_method(h,method,receiver)]:
    made=perform(h,Allocate(method))
    return Then(Allocate(method),fresh,field_insert(made,method,receiver,allocated_live(h,method),
        allocation_keeps_live(h,method,receiver,self_live)))


def edges_from_fields(method:Nat,callable_obj:Nat,receiver:Nat,fields:list[Nat],rest:List[Edge])->List[Edge]:
    match fields:
        case []:return rest
        case [offset,*tail]:
            return edges_from_fields(method,callable_obj,receiver,tail,
                Cons(Ref(method,callable_obj if offset==64 else receiver),rest))


def regular_edges(h:Heap,method:Nat,callable_obj:Nat,receiver:Nat)->Eq[
        regular_method(h,method,callable_obj,receiver).edges,edges_from_fields(method,callable_obj,receiver,taken(False),h.edges)]:
    return Refl()


def address_edges(h:Heap,method:Nat,receiver:Nat)->Eq[
        address_method(h,method,receiver).edges,edges_from_fields(method,0,receiver,taken(True),h.edges)]:
    return Refl()


def regular_sound(h:Heap,method:Nat,callable_obj:Nat,receiver:Nat,good:Sound[h],
        fresh:Eq[h.live(method),False],callee:Eq[h.live(callable_obj),True],self_live:Eq[h.live(receiver),True])->Sound[
        regular_method(h,method,callable_obj,receiver)]:
    return run_good(h,regular_method(h,method,callable_obj,receiver),regular_run(h,method,callable_obj,receiver,fresh,callee,self_live),good)


def address_sound(h:Heap,method:Nat,receiver:Nat,good:Sound[h],fresh:Eq[h.live(method),False],
        self_live:Eq[h.live(receiver),True])->Sound[address_method(h,method,receiver)]:
    return run_good(h,address_method(h,method,receiver),address_run(h,method,receiver,fresh,self_live),good)


def failure_run(h:Heap,callable_obj:Nat,live:Eq[h.live(callable_obj),True])->Run[
        h,perform(retained_callable(h,callable_obj),Release(callable_obj))]:
    return Then(Acquire(callable_obj),live,Then(Release(callable_obj),retained_positive(h.owners,callable_obj),Stop()))


def receiver_immediate_run(h:Heap,method:Nat,callable_obj:Nat,
        fresh:Eq[h.live(method),False],callee:Eq[h.live(callable_obj),True])->Run[h,callable_field(h,method,callable_obj)]:
    # A tagged receiver contributes no modeled heap reference.
    keep=retained_callable(h,callable_obj)
    return Then(Acquire(callable_obj),callee,Then(Allocate(method),fresh,
        Then(Give(method,callable_obj),Both(allocated_live(keep,method),
            raise_preserves_positive(keep.owners,method,callable_obj,retained_positive(h.owners,callable_obj))),Stop())))


def no_heap_targets_run(h:Heap,method:Nat,fresh:Eq[h.live(method),False])->Run[h,perform(h,Allocate(method))]:
    # A raw C address and a tagged receiver contribute no counted edge.
    return Then(Allocate(method),fresh,Stop())
