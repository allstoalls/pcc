"""Transport the collector's actual Reads/Exact through a quiet weak pass.

The projected weak metadata edits do not alter the strong locations; the
actual weak visitor's role 3 is ignored by Reads. A zero successful early
queue count adds no owners. This derives the graph/count correspondence
used by the quiet disposal theorem rather than assuming it independently.
The actual slot shape/tag, live weak identities, and auxiliary frame must
still be established for the concrete pass.
"""
from __future__ import annotations

from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import Edge, Exact, First, Later, Member, into
from pcc.proof.collector_refinement import Layout, NoSlots, Plain, Reads, Strong, Weak
from pcc.proof.early_weakref import actual_early, zero_queued_counts
from pcc.proof.early_weakref_source import Queued
from pcc.proof.memory import At, Field, Memory, Slot
from pcc.proof.prelude import Cons, Eq, List, Maybe, Nil, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Int, Nat, Pi, nonneg
from pcc.proof.weak_metadata import WeakEdits, strong_preserved
from pcc.proof.weak_metadata_source import Edit, apply_metadata, weak_strong_slot


def preserve_reads(k: Layout,m: Memory,after: Memory,slots: List[Slot],refs: List[Nat],
        previous: Reads[k,m,slots,refs],
        frame: Pi[Nat,lambda b:Pi[Nat,lambda o:Pi[Int,lambda role:Fn[
            Member[Field(At(b,o),role),slots],Eq[role==nonneg(3),False],
            Eq[after.heap(b)(o),m.heap(b)(o)]]]]]) -> Reads[k,after,slots,refs]:
    match slots,refs,previous:
        case Nil(),Nil(),NoSlots():
            return NoSlots()
        case Cons(Field(place,role),rest),_,Weak(weak,more):
            return Weak(weak,preserve_reads(k,m,after,rest,refs,more,
                lambda b:lambda o:lambda r:lambda member:lambda strong:frame(b)(o)(r)(Later(member))(strong)))
        case Cons(Field(At(b,o),role),rest),_,Plain(q,strong,apart,word,plain,more):
            return Plain(q,strong,apart,trans(frame(b)(o)(role)(First())(strong),word),plain,
                preserve_reads(k,m,after,rest,refs,more,
                    lambda x:lambda p:lambda r:lambda member:lambda owned:frame(x)(p)(r)(Later(member))(owned)))
        case Cons(Field(At(b,o),role),rest),Cons(child,tail),Strong(strong,apart,word,more):
            return Strong(strong,apart,trans(frame(b)(o)(role)(First())(strong),word),
                preserve_reads(k,m,after,rest,tail,more,
                    lambda x:lambda p:lambda r:lambda member:lambda owned:frame(x)(p)(r)(Later(member))(owned)))


def metadata_reads(k: Layout,m: Memory,edits: List[Edit],weak: Fn[Nat,Bool],strong: Fn[Nat,Nat,Bool],
        actual: WeakEdits[weak,edits],roles: Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[
            Eq[weak(b),True],Eq[strong(b)(o),True],Eq[weak_strong_slot(o),True]]]],
        slots: List[Slot],refs: List[Nat],previous: Reads[k,m,slots,refs],
        classified: Pi[Nat,lambda b:Pi[Nat,lambda o:Pi[Int,lambda role:Fn[
            Member[Field(At(b,o),role),slots],Eq[role==nonneg(3),False],Eq[strong(b)(o),True]]]]]) -> Reads[
        k,apply_metadata(m,edits),slots,refs]:
    return preserve_reads(k,m,apply_metadata(m,edits),slots,refs,previous,
        lambda b:lambda o:lambda role:lambda member:lambda owned:strong_preserved(
            m,edits,weak,strong,actual,roles,b,o,classified(b)(o)(role)(member)(owned)))


def exact_after_zero_queue(edges: List[Edge],owners: Fn[Nat,Nat],old_counts: Fn[Nat,Nat],
        held: Fn[Nat,Bool],actual_owners: Fn[Nat,Nat],available: Bool,rows: List[Maybe[Nat]],
        directory: List[List[Maybe[Nat]]],
        zero: Eq[actual_early(Queued(0,owners),available,rows,directory).count,0],
        observed: Pi[Nat,lambda v:Eq[actual_owners(v),actual_early(Queued(0,owners),available,rows,directory).counts(v)]],
        earlier: Exact(edges,owners,old_counts,held)) -> Exact(edges,actual_owners,old_counts,held):
    return lambda v:trans(earlier(v),cong(lambda n:counted(n,into(edges,v),held(v)),
        sym(trans(observed(v),zero_queued_counts(owners,available,rows,directory,v,zero)))))
