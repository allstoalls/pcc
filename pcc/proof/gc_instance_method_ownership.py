"""The instance-method wrapper retains and visits a distinct callable edge."""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import Eq,Refl,And,Both
from pcc.proof.memory import Memory,At,Link,Null,put
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.collection import Ref,Member
from pcc.proof.heap_safety import Heap,Sound,Allocate,perform,Run,Then,Stop,run_good
from pcc.proof.collector_counted_heap import longer
from pcc.proof.gc_mutator_field_moves import field_insert,field_remove
from pcc.proof.gc_bound_method_publication import allocated_live,allocation_keeps_live
from pcc.proof.instance_method_ownership_source import type_word,callable_word,wrapper_bytes,slot_role


def layout_contract()->And[Eq[type_word()==callable_word(),False],
        And[Eq[callable_word()+8<=wrapper_bytes(),True],Eq[slot_role(type_word()),2]]]:
    return Both(Refl(),Both(Refl(),Refl()))


def callable_visited_as_owned()->Eq[slot_role(callable_word()),1]:
    return Refl()


def stores_callable(m:Memory,wrapper:Nat,callable_obj:Nat)->Memory:
    return put(m,At(wrapper,callable_word()),0,Link(At(callable_obj,0)))


def clears_callable(m:Memory,wrapper:Nat)->Memory:
    return put(m,At(wrapper,callable_word()),0,Link(Null()))


def publication_preserves_type(m:Memory,wrapper:Nat,callable_obj:Nat)->And[
        Eq[stores_callable(m,wrapper,callable_obj).heap(wrapper)(type_word()),m.heap(wrapper)(type_word())],
        Eq[stores_callable(m,wrapper,callable_obj).heap(wrapper)(callable_word()),Link(At(callable_obj,0))]]:
    return Both(put_away(m,wrapper,callable_word(),Link(At(callable_obj,0)),wrapper,type_word(),Refl()),
        put_here(m,wrapper,callable_word(),Link(At(callable_obj,0))))


def clear_preserves_type(m:Memory,wrapper:Nat)->And[
        Eq[clears_callable(m,wrapper).heap(wrapper)(type_word()),m.heap(wrapper)(type_word())],
        Eq[clears_callable(m,wrapper).heap(wrapper)(callable_word()),Link(Null())]]:
    return Both(put_away(m,wrapper,callable_word(),Link(Null()),wrapper,type_word(),Refl()),
        put_here(m,wrapper,callable_word(),Link(Null())))


from pcc.proof.heap_safety import Acquire,Give,Take,Release


def instance_method(h:Heap,w:Nat,f:Nat)->Heap:
    return perform(perform(perform(h,Allocate(w)),Acquire(f)),Give(w,f))


def source_constructor(h:Heap,w:Nat,f:Nat,fresh:Eq[h.live(w),False],live:Eq[h.live(f),True])->Run[h,instance_method(h,w,f)]:
    born=perform(h,Allocate(w))
    made:Run[h,born]=Then(Allocate(w),fresh,Stop())
    return longer(h,born,instance_method(h,w,f),made,
        field_insert(born,w,f,allocated_live(h,w),allocation_keeps_live(h,w,f,live)))


def source_clear(h:Heap,w:Nat,f:Nat,owned:Member[Ref(w,f),h.edges])->Run[
        h,perform(perform(h,Take(w,f)),Release(f))]:
    return field_remove(h,w,f,owned)
