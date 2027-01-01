"""Source-bound super operand root prefix and result transfer.

The caller's receiver is a borrowed frame. Each successful non-null
stored-field read gives an owner to the next slot. Error or unbound
stops before incrementing the index. Reverse prefix cleanup never
clears the result slot, and take_slot transfers the result without
a count change after both frames have left.
"""
from __future__ import annotations

from dataclasses import dataclass
from pcc.proof.runtime import Data, Nat, Bool
from pcc.proof.prelude import List, Nil, Cons, Maybe, Nothing, Just
from pcc.proof.callback_hold_ownership import append
from pcc.proof.collector_finish import size_of


class Read(Data):pass


@dataclass(frozen=True)
class Owned(Read):
    value:Nat


@dataclass(frozen=True)
class Unbound(Read):pass


@dataclass(frozen=True)
class Rejected(Read):pass


def operand_limit()->Nat:
    return 3


def result_slot()->Nat:
    return 3


def owned_frame_words()->Nat:
    return 4


def borrowed_frame_words()->Nat:
    return 1


def prefix(reads:List[Read],limit:Nat)->List[Nat]:
    match limit,reads:
        case 0,_:return Nil()
        case _,Nil():return Nil()
        case _,Cons(Owned(v),rest):return Cons(v,prefix(rest,limit-1))
        case _,Cons(_,rest):return Nil()


def cleanup_indices(index:Nat)->List[Nat]:
    match index:
        case 0:return Nil()
        case _:return Cons(index-1,cleanup_indices(index-1))


def cleanup_values(vals:List[Nat])->List[Nat]:
    match vals:
        case Nil():return Nil()
        case Cons(v,rest):return append(cleanup_values(rest),Cons(v,Nil()))


def result_ready(reads:List[Read],error:Bool)->Bool:
    return size_of(prefix(reads,operand_limit()))==operand_limit() and not error


def transfer_result(result:Maybe[Nat])->Maybe[Nat]:
    return result
