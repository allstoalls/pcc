"""Address-space packing bounds for successfully materialized nodes.

A source node occupies 40 contiguous bytes. Ordered non-overlapping
physical ranges imply candidate-array and survivor-array size bounds
in a 64-bit address space. The ordered roster and physical allocation
extent correspondence are explicit premises, not inferred from merely
different abstract node identities.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data,linear,suc
from pcc.proof.prelude import Eq,List,Nil,Cons
from pcc.proof.collector_finish import size_of


class Packed[lo:Nat,hi:Nat,rows:List[Nat]](Data):
    """Physical non-overlapping forty-byte node ranges in sorted order."""


@dataclass(frozen=True)
class End[lo:Nat,hi:Nat](Packed[lo,hi,Nil()]):
    ordered:Eq[lo<=hi,True]


@dataclass(frozen=True)
class Next[lo:Nat,hi:Nat,start:Nat,rest:List[Nat]](Packed[lo,hi,Cons(start,rest)]):
    ordered:Eq[lo<=start,True]
    more:Packed[start+40,hi,rest]


def packed_bytes(lo:Nat,hi:Nat,rows:List[Nat],packed:Packed[lo,hi,rows])->Eq[lo+40*size_of(rows)<=hi,True]:
    match rows,packed:
        case Nil(),End(ordered):return ordered
        case Cons(start,rest),Next(ordered,more):
            return linear(ordered,packed_bytes(start+40,hi,rest,more))


def signed_candidate_and_survivor_bound(lo:Nat,hi:Nat,rows:List[Nat],packed:Packed[lo,hi,rows],
        count:Nat,selection:Eq[count<=size_of(rows),True],address_space:Eq[hi<=18446744073709551616,True])->Eq[
            count<1152921504606846975,True]:
    return linear(packed_bytes(lo,hi,rows,packed),selection,address_space)


def signed_survivor_bytes_from_nodes(lo:Nat,hi:Nat,rows:List[Nat],packed:Packed[lo,hi,rows],
        count:Nat,selection:Eq[count<=size_of(rows),True],address_space:Eq[hi<=18446744073709551616,True])->Eq[
            (count+1)*8<=9223372036854775807,True]:
    return linear(signed_candidate_and_survivor_bound(lo,hi,rows,packed,count,selection,address_space))
