"""A real stopped clear's debit branch excludes direct forced disposal.

The source does not py_decref a child that the actual final verdict will
force-dispose. The selected ordinary-last-owner clear branch therefore
does not create a FIFO credit for a direct-free target. An event's
observed target liveness and exact branch verdict are enough to derive
QueueLive for the late rows; no second independent live-set assertion.
This is the slot-clear route, not a proof covering other sources of
deferred debits such as a weakref's internal owner or finalizer holds.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data,rewrite,linear,impossible
from pcc.proof.prelude import Eq,List,Cons,Nil,Refl,trans,sym,Inl,Inr,cong
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.collector_refinement import look
from pcc.proof.collector_dispose import Deal,Ready
from pcc.proof.collector_clear import refs_to,frees
from pcc.proof.gc_disposal_pre_release_model import pre_release_model
from pcc.proof.gc_private_tail_hold_transfer import privateized
from pcc.proof.gc_deferred_owner_heap_overlay import QueueLive
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow,Row,owner_rows


def live_clear_target(d:Deal,ready:Ready[d],v:Nat,live:Eq[d.live(v),True],
        debit:Eq[frees(d.j.s.k,d.active,d.g,d.j.kind,v),False])->Eq[privateized(pre_release_model(d)).live(v),True]:
    not_freed=trans(sym(ready.dies(v)),debit)
    return rewrite(not_freed,live)


class SourceClearRows[d:Deal,rows:List[QueueRow]](Data):pass


@dataclass(frozen=True)
class NoClearRows[d:Deal](SourceClearRows[d,Nil()]):pass


@dataclass(frozen=True)
class ClearRow[d:Deal,cell:Nat,v:Nat,rest:List[QueueRow]](SourceClearRows[d,Cons(Row(cell,v),rest)]):
    live:Eq[d.live(v),True]
    debit:Eq[frees(d.j.s.k,d.active,d.g,d.j.kind,v),False]
    tail:SourceClearRows[d,rest]


def row_live(d:Deal,ready:Ready[d],rows:List[QueueRow],history:SourceClearRows[d,rows],q:Nat,
        present:Eq[1<=refs_to(q,owner_rows(rows)),True])->Eq[privateized(pre_release_model(d)).live(q),True]:
    match rows,history:
        case Nil(),NoClearRows():return impossible(present)
        case Cons(Row(c,v),rest),ClearRow(live,debit,tail):
            match look(q==v):
                case Inl(same):
                    match nat_eq_true(q,v,same):
                        case Refl():return live_clear_target(d,ready,v,live,debit)
                case Inr(other):
                    unchanged:Eq[refs_to(q,owner_rows(Cons(Row(c,v),rest))),refs_to(q,owner_rows(rest))]=rewrite(other,Refl())
                    return row_live(d,ready,rest,tail,q,trans(sym(cong(lambda n:1<=n,unchanged)),present))


def late_clear_rows_live(d:Deal,ready:Ready[d],rows:List[QueueRow],history:SourceClearRows[d,rows])->QueueLive(
        privateized(pre_release_model(d)),owner_rows(rows)):
    return lambda q:lambda present:row_live(d,ready,rows,history,q,present)


# The Boolean query is the exact branch discriminator in the already
# extracted source_clear_slot, evaluated after the slot store. It reads
# actual registry/node state and type word; this is not a free-set oracle.
from pcc.proof.runtime import Bool,Pi,Fn,nonneg
from pcc.proof.memory import World,Memory,At,Done,Out,State,Count,load_number,bind
from pcc.proof.collector_refinement import Layout,Indexed,one_if,step
from pcc.proof.collector_disposal_source import pcc_gc_cycle_is_unreachable
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_clear import is_dead,dead,inner_verdict


def direct_bypass_query(w:World,m:Memory,v:Nat)->Out[Bool]:
    return bind(pcc_gc_cycle_is_unreachable(w,m,At(v,0)),lambda image:lambda answer:
        bind(load_number(image,At(v,0),8),lambda image:lambda tag:Done(image,not deferred_kind(tag)))
            if not (answer==nonneg(0)) else Done(image,False))


def actual_bypass_query(d:Deal,m:Memory,v:Nat,index:Indexed[d.j.s.w,d.j.s.k],
        states:Pi[Nat,lambda q:Fn[Eq[d.j.s.k.tracked(q),True],Eq[m.heap(d.j.s.k.node(q))(16),State(d.g(q))]]],
        subset:Eq[m.globals(0),State(d.active)],tag:Eq[m.heap(v)(8),Count(d.j.kind(v))])->Eq[
            direct_bypass_query(d.j.s.w,m,v),Done(m,frees(d.j.s.k,d.active,d.g,d.j.kind,v))]:
    query=is_dead(d.j.s.w,d.j.s.k,d.active,d.g,m,v,index,states,subset)
    return step(query,inner_verdict(m,v,dead(d.j.s.k,d.active,d.g,v),d.j.kind(v),tag))


def bool_result(out:Out[Bool])->Bool:
    match out:
        case Done(_,value):return value
        case _:return True


def done_false(m:Memory,x:Bool,observed:Eq[Done(m,x),Done(m,False)])->Eq[x,False]:
    return cong(bool_result,observed)


def actual_debit_preserves_target(d:Deal,ready:Ready[d],m:Memory,v:Nat,live:Eq[d.live(v),True],
        index:Indexed[d.j.s.w,d.j.s.k],
        states:Pi[Nat,lambda q:Fn[Eq[d.j.s.k.tracked(q),True],Eq[m.heap(d.j.s.k.node(q))(16),State(d.g(q))]]],
        subset:Eq[m.globals(0),State(d.active)],tag:Eq[m.heap(v)(8),Count(d.j.kind(v))],
        observed:Eq[direct_bypass_query(d.j.s.w,m,v),Done(m,False)])->Eq[privateized(pre_release_model(d)).live(v),True]:
    return live_clear_target(d,ready,v,live,done_false(m,frees(d.j.s.k,d.active,d.g,d.j.kind,v),
        trans(sym(actual_bypass_query(d,m,v,index,states,subset,tag)),observed)))
