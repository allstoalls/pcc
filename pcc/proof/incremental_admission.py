"""One admitted full-graph node for a repeated stable live side identity.

The production cursor may restart on allocator growth. The selected _add
continuation increments the used block count only for an actual new index
entry. Once the resolved side word is occupied, a second attempt returns
zero and changes neither the count nor the original mapping. The proof cut
is after scratch-node initialization, under stable exclusive ownership.
"""
from __future__ import annotations

from pcc.proof.incremental_admission_source import actual_admit_after_fields, count_after_index, cursor_position
from pcc.proof.primary_side_index import insert_empty_side, duplicate_preserves_node, published
from pcc.proof.collector_refinement import step, stores_count
from pcc.proof.root_transfer import put_away, put_here
from pcc.proof.memory import At, Count, Done, Link, Memory, Null, same_ptr, cell, put
from pcc.proof.prelude import Eq, Refl, Tt, trans
from pcc.proof.runtime import Nat, Int, nonneg, rewrite


def changed_table_restarts(previous: Nat,current: Nat,slot: Nat,
        changed: Eq[previous==current,False]) -> Eq[cursor_position(previous,current,slot),0]:
    return rewrite(changed,Refl())


def same_table_keeps_cursor(previous: Nat,current: Nat,position: Nat,
        same: Eq[previous==current,True]) -> Eq[cursor_position(previous,current,position),position]:
    return rewrite(same,Refl())


def non_insert_keeps_count(m: Memory,block: Nat,used: Nat,result: Int,
        failed: Eq[result==nonneg(1),False]) -> Eq[count_after_index(m,At(block,0),used,result),Done(m,Tt())]:
    return rewrite(failed,Refl())


def admitted(m: Memory,node: Nat,b: Nat,o: Nat,block: Nat,used: Nat) -> Memory:
    return put(published(m,b,o,node),At(block,0),8,Count(nonneg(used)+nonneg(1)))


def actual_first_admission(m: Memory,obj: Nat,node: Nat,b: Nat,o: Nat,block: Nat,used: Nat,
        empty: Eq[cell(m,At(b,o),0),Link(Null())],
        count: Eq[cell(m,At(block,0),8),Count(nonneg(used))],
        separate: Eq[same_ptr(At(block,8),At(b,o)),False]) -> Eq[
        actual_admit_after_fields(m,At(obj,0),At(node,0),At(b,o),At(block,0),used),
        Done(admitted(m,node,b,o,block,used),Tt())]:
    preserved=trans(put_away(m,b,o,Link(At(node,0)),block,8,separate),count)
    return step(insert_empty_side(m,obj,node,b,o,empty),
        stores_count(published(m,b,o,node),At(block,0),8,nonneg(used),nonneg(used)+nonneg(1),preserved))


def actual_duplicate_admission(m: Memory,obj: Nat,scratch: Nat,b: Nat,o: Nat,block: Nat,used: Nat,existing: Nat,
        occupied: Eq[cell(m,At(b,o),0),Link(At(existing,0))]) -> Eq[
        actual_admit_after_fields(m,At(obj,0),At(scratch,0),At(b,o),At(block,0),used),Done(m,Tt())]:
    return step(duplicate_preserves_node(m,obj,scratch,b,o,existing,occupied),Refl())


def first_then_duplicate(m: Memory,obj: Nat,node: Nat,scratch: Nat,b: Nat,o: Nat,block: Nat,used: Nat,
        empty: Eq[cell(m,At(b,o),0),Link(Null())],
        count: Eq[cell(m,At(block,0),8),Count(nonneg(used))],
        forward: Eq[same_ptr(At(block,8),At(b,o)),False],
        backward: Eq[same_ptr(At(b,o),At(block,8)),False]) -> Eq[
        actual_admit_after_fields(admitted(m,node,b,o,block,used),At(obj,0),At(scratch,0),At(b,o),At(block,0),used+1),
        Done(admitted(m,node,b,o,block,used),Tt())]:
    occupied=trans(put_away(published(m,b,o,node),block,8,Count(nonneg(used)+nonneg(1)),b,o,backward),
        put_here(m,b,o,Link(At(node,0))))
    return actual_duplicate_admission(admitted(m,node,b,o,block,used),obj,scratch,b,o,block,used+1,node,occupied)
