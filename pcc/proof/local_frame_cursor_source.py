"""Local arena free/retired queues and the stopped-walk depth cut.

The entry already belongs to a private arena's active chain. Under a
stable allocation/partition invariant, unlink preserves its old next
link, invalidates its slot and count, and appends the entry to retired
rather than free when any visitor remains. A take consumes only the
free head; a newly allocated chunk entry has distinct live storage.
The last visitor moves retired to free. Native owner identity and
validly nested visits are required premises.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,Bool,Int,nonneg
from pcc.proof.prelude import List,Cons,Nil,monus


class Pool(Data):pass
@dataclass(frozen=True)
class Queues(Pool):
    depth:Nat
    free:List[Nat]
    retired:List[Nat]


def retire(p:Pool,node:Nat)->Pool:
    return Queues(p.depth,Cons(node,p.free),p.retired) if p.depth==0 else Queues(p.depth,p.free,Cons(node,p.retired))


def enter_visit(p:Pool)->Pool:
    return Queues(p.depth+1,p.free,p.retired)


def flush(free:List[Nat],retired:List[Nat])->List[Nat]:
    match retired:
        case Nil():return free
        case Cons(node,rest):return flush(Cons(node,free),rest)


def exit_visit(p:Pool)->Pool:
    depth=monus(p.depth,1)
    return Queues(depth,flush(p.free,p.retired),Nil()) if depth==0 else Queues(depth,p.free,p.retired)


def remaining_free(free:List[Nat])->List[Nat]:
    match free:
        case Nil():return Nil()
        case Cons(_,rest):return rest


def next_is(free:List[Nat],node:Nat)->Bool:
    match free:
        case Nil():return False
        case Cons(first,_):return first==node


def contains(rows:List[Nat],node:Nat)->Bool:
    match rows:
        case Nil():return False
        case Cons(first,rest):return first==node or contains(rest,node)


class Descriptor(Data):pass
@dataclass(frozen=True)
class Frame(Descriptor):
    following:Nat
    active:Bool
    count:Int


def withdrawn(old:Descriptor)->Descriptor:
    return Frame(old.following,False,nonneg(0))


def visit_row(row:Descriptor,borrowed:Bool)->Bool:
    return row.active and ((row.count<nonneg(0) and borrowed) or (nonneg(0)<row.count and not borrowed))
