"""Continuation root cache publication and withdrawal, under a stable cut.

A linked cache entry is dormant with null map and slots and zero count.
Reuse fills the slot pointer and count before publishing the map last.
Withdrawal clears the map first and then clears slots/count before
putting the node on the thread-private cache. The graph-mode path
allocates and publishes a fully initialized linked node instead.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data


class Row(Data):pass
@dataclass(frozen=True)
class RootRow(Row):
    mapped:Bool
    slots:Bool
    count:Nat
    capacity:Nat


def dormant(cap:Nat)->Row:
    return RootRow(False,False,0,cap)


def fill_slots(r:Row)->Row:
    return RootRow(r.mapped,True,r.count,r.capacity)


def fill_count(r:Row,n:Nat)->Row:
    return RootRow(r.mapped,r.slots,n,r.capacity)


def publish(r:Row)->Row:
    return RootRow(True,r.slots,r.count,r.capacity)


def clear_map(r:Row)->Row:
    return RootRow(False,r.slots,r.count,r.capacity)


def clear_slots(r:Row)->Row:
    return RootRow(r.mapped,False,r.count,r.capacity)


def clear_count(r:Row)->Row:
    return RootRow(r.mapped,r.slots,0,r.capacity)


def ready(r:Row,n:Nat)->Bool:
    return r.slots and (0<n and (n<=r.capacity and r.count==n))


def visible(r:Row)->Bool:
    return r.mapped


def prepare_cached(cap:Nat,n:Nat)->Row:
    return fill_count(fill_slots(dormant(cap)),n)


def reuse_cached(cap:Nat,n:Nat)->Row:
    return publish(prepare_cached(cap,n))


def retire_cached(r:Row)->Row:
    return clear_count(clear_slots(clear_map(r)))
