"""Model ordinary counted pointer replacement by allowed ownership moves.

The new reference is retained before publication. Removing the old
field transfers its counted credit to the displaced-owner obligation;
installing the new field transfers the retained credit into the graph.
The displaced credit may survive until the transaction releases its
lock or a deferred drop is drained. The two intermediate credit
transfers do not modify the physical header counts.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,linear,rewrite
from pcc.proof.prelude import Eq,Refl,Both,Inl,Inr
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.collection import Ref,Member
from pcc.proof.collector_refinement import look
from pcc.proof.heap_safety import Heap,Sound,Acquire,Release,Take,Give,Run,Then,Stop,perform,raised,lowered,run_good
from pcc.proof.collector_counted_heap import longer,one


def retained_positive(f:Fn[Nat,Nat],q:Nat)->Eq[1<=raised(f,q)(q),True]:
    return rewrite(nat_eq_refl(q),linear())


def raise_preserves_positive(f:Fn[Nat,Nat],v:Nat,q:Nat,positive:Eq[1<=f(q),True])->Eq[1<=raised(f,v)(q),True]:
    match look(v==q):
        case Inl(yes):return rewrite(yes,linear(positive))
        case Inr(no):return rewrite(no,positive)


def after_new(h:Heap,new:Nat)->Heap:
    return perform(h,Acquire(new))


def after_displace(h:Heap,s:Nat,old:Nat,new:Nat)->Heap:
    return perform(after_new(h,new),Take(s,old))


def after_publish(h:Heap,s:Nat,old:Nat,new:Nat)->Heap:
    return perform(after_displace(h,s,old,new),Give(s,new))


def after_finish(h:Heap,s:Nat,old:Nat,new:Nat)->Heap:
    return perform(after_publish(h,s,old,new),Release(old))


def retained_for_publish(h:Heap,s:Nat,old:Nat,new:Nat)->Eq[1<=after_displace(h,s,old,new).owners(new),True]:
    return raise_preserves_positive(raised(h.owners,new),old,new,retained_positive(h.owners,new))


def displaced_credit(h:Heap,s:Nat,old:Nat,new:Nat)->Eq[1<=after_publish(h,s,old,new).owners(old),True]:
    match look(new==old):
        case Inl(same):
            match nat_eq_true(new,old,same):
                case Refl():
                    return rewrite(nat_eq_refl(old),linear())
        case Inr(different):
            return rewrite(different,retained_positive(h.owners,old))


def field_swap_publish(h:Heap,s:Nat,old:Nat,new:Nat,
        source_live:Eq[h.live(s),True],new_live:Eq[h.live(new),True],
        old_edge:Member[Ref(s,old),h.edges])->Run[h,after_publish(h,s,old,new)]:
    return Then(Acquire(new),new_live,Then(Take(s,old),old_edge,
        Then(Give(s,new),Both(source_live,retained_for_publish(h,s,old,new)),Stop())))


def field_swap_finish(h:Heap,s:Nat,old:Nat,new:Nat,
        source_live:Eq[h.live(s),True],new_live:Eq[h.live(new),True],
        old_edge:Member[Ref(s,old),h.edges])->Run[h,after_finish(h,s,old,new)]:
    return longer(h,after_publish(h,s,old,new),after_finish(h,s,old,new),
        field_swap_publish(h,s,old,new,source_live,new_live,old_edge),
        one(after_publish(h,s,old,new),Release(old),displaced_credit(h,s,old,new)))


def field_insert(h:Heap,s:Nat,new:Nat,source_live:Eq[h.live(s),True],new_live:Eq[h.live(new),True])->Run[
        h,perform(perform(h,Acquire(new)),Give(s,new))]:
    return Then(Acquire(new),new_live,Then(Give(s,new),Both(source_live,retained_positive(h.owners,new)),Stop()))


def field_remove(h:Heap,s:Nat,old:Nat,old_edge:Member[Ref(s,old),h.edges])->Run[
        h,perform(perform(h,Take(s,old)),Release(old))]:
    return Then(Take(s,old),old_edge,Then(Release(old),retained_positive(h.owners,old),Stop()))


def swap_sound(h:Heap,s:Nat,old:Nat,new:Nat,good:Sound[h],
        source_live:Eq[h.live(s),True],new_live:Eq[h.live(new),True],old_edge:Member[Ref(s,old),h.edges])->Sound[after_finish(h,s,old,new)]:
    return run_good(h,after_finish(h,s,old,new),field_swap_finish(h,s,old,new,source_live,new_live,old_edge),good)
