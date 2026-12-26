"""Checked finite writes to distinct fields of an admitted node."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_refinement import and_left_false, branch, differ, step, true_is_false
from pcc.proof.collector_boolean import and_right_false
from pcc.proof.arithmetic import band_left, band_right, bor_left, bor_right, nat_eq_of_eq, nat_eq_refl, not_true
from pcc.proof.memory import At, Cell, Done, Memory, Out, bind, cell, put, same_kind, store
from pcc.proof.prelude import Cons, Eq, List, Nil, Refl, Tt, Unit, cong, sym, trans
from pcc.proof.root_transfer import put_away
from pcc.proof.runtime import Bool, Data, Nat, rewrite


def reverse_neq(a: Nat,b: Nat,apart: Eq[a==b,False]) -> Eq[b==a,False]:
    return differ(b,a,lambda e:true_is_false(a==b,nat_eq_of_eq(a,b,sym(e)),apart))


class FieldWord(Data):
    pass


@dataclass(frozen=True)
class WriteWord(FieldWord):
    offset: Nat
    value: Cell


def write_fields(m: Memory,owner: Nat,words: List[FieldWord]) -> Out[Unit]:
    match words:
        case Nil():
            return Done(m,Tt())
        case Cons(first,rest):
            return bind(store(m,At(owner,first.offset),0,first.value),
                lambda n:lambda _:write_fields(n,owner,rest))


def written_fields(m: Memory,owner: Nat,words: List[FieldWord]) -> Memory:
    match words:
        case Nil():
            return m
        case Cons(first,rest):
            return written_fields(put(m,At(owner,first.offset),0,first.value),owner,rest)


def has_offset(words: List[FieldWord],offset: Nat) -> Bool:
    match words:
        case Nil():
            return False
        case Cons(first,rest):
            return first.offset==offset or has_offset(rest,offset)


def distinct_fields(words: List[FieldWord]) -> Bool:
    match words:
        case Nil():
            return True
        case Cons(first,rest):
            return not has_offset(rest,first.offset) and distinct_fields(rest)


class Writable[m: Memory,owner: Nat,words: List[FieldWord]](Data):
    pass


@dataclass(frozen=True)
class WriteEnd[m: Memory,owner: Nat](Writable[m,owner,Nil()]):
    pass


@dataclass(frozen=True)
class WriteReady[m: Memory,owner: Nat,first: FieldWord,rest: List[FieldWord]](
        Writable[m,owner,Cons(first,rest)]):
    room: Eq[same_kind(cell(m,At(owner,first.offset),0),first.value),True]
    more: Writable[m,owner,rest]


def rest_after_write(m: Memory,owner: Nat,o: Nat,v: Cell,words: List[FieldWord],
        ready: Writable[m,owner,words],apart: Eq[has_offset(words,o),False]) -> Writable[
        put(m,At(owner,o),0,v),owner,words]:
    match words,ready:
        case (Nil(),WriteEnd()):
            return WriteEnd()
        case (Cons(first,rest),WriteReady(room,more)):
            return WriteReady(trans(cong(lambda old:same_kind(old,first.value),
                put_away(m,owner,o,v,owner,first.offset,
                    and_left_false(first.offset==o,owner==owner,
                        bor_left(first.offset==o,has_offset(rest,o),apart)))),room),
                rest_after_write(m,owner,o,v,rest,more,
                    bor_right(first.offset==o,has_offset(rest,o),apart)))


def fields_written(m: Memory,owner: Nat,words: List[FieldWord],ready: Writable[m,owner,words],
        distinct: Eq[distinct_fields(words),True]) -> Eq[
        write_fields(m,owner,words),Done(written_fields(m,owner,words),Tt())]:
    match words,ready:
        case (Nil(),WriteEnd()):
            return Refl()
        case (Cons(first,rest),WriteReady(room,more)):
            return step(branch(room,Refl()),fields_written(put(m,At(owner,first.offset),0,first.value),owner,rest,
                rest_after_write(m,owner,first.offset,first.value,rest,more,
                    not_true(has_offset(rest,first.offset),
                        band_left(not has_offset(rest,first.offset),distinct_fields(rest),distinct))),
                band_right(not has_offset(rest,first.offset),distinct_fields(rest),distinct)))


def other_block_fields(m: Memory,owner: Nat,words: List[FieldWord],b: Nat,o: Nat,
        apart: Eq[b==owner,False]) -> Eq[
        cell(written_fields(m,owner,words),At(b,o),0),cell(m,At(b,o),0)]:
    match words:
        case Nil():
            return Refl()
        case Cons(first,rest):
            return trans(other_block_fields(put(m,At(owner,first.offset),0,first.value),owner,rest,b,o,apart),
                put_away(m,owner,first.offset,first.value,b,o,and_right_false(o==first.offset,b==owner,apart)))


def fields_keep_global(m: Memory,owner: Nat,words: List[FieldWord],g: Nat) -> Eq[
        written_fields(m,owner,words).globals(g),m.globals(g)]:
    match words:
        case Nil():
            return Refl()
        case Cons(first,rest):
            return fields_keep_global(put(m,At(owner,first.offset),0,first.value),owner,rest,g)


def ready_after_other_block(m: Memory,owner: Nat,words: List[FieldWord],b: Nat,o: Nat,v: Cell,
        ready: Writable[m,owner,words],apart: Eq[owner==b,False]) -> Writable[
        put(m,At(b,o),0,v),owner,words]:
    match words,ready:
        case (Nil(),WriteEnd()):
            return WriteEnd()
        case (Cons(first,rest),WriteReady(room,more)):
            return WriteReady(trans(cong(lambda old:same_kind(old,first.value),
                put_away(m,b,o,v,owner,first.offset,and_right_false(first.offset==o,owner==b,apart))),room),
                ready_after_other_block(m,owner,rest,b,o,v,more,apart))


def fields_keep_offset(m: Memory,owner: Nat,words: List[FieldWord],o: Nat,
        apart: Eq[has_offset(words,o),False]) -> Eq[
        cell(written_fields(m,owner,words),At(owner,o),0),cell(m,At(owner,o),0)]:
    match words:
        case Nil():
            return Refl()
        case Cons(first,rest):
            return trans(fields_keep_offset(put(m,At(owner,first.offset),0,first.value),owner,rest,o,
                bor_right(first.offset==o,has_offset(rest,o),apart)),
                put_away(m,owner,first.offset,first.value,owner,o,
                    and_left_false(o==first.offset,owner==owner,
                        reverse_neq(first.offset,o,bor_left(first.offset==o,has_offset(rest,o),apart)))))


def value_after_fields(words: List[FieldWord],o: Nat,old: Cell) -> Cell:
    match words:
        case Nil():
            return old
        case Cons(first,rest):
            return value_after_fields(rest,o,first.value if o==first.offset else old)


def own_field_step(m: Memory,owner: Nat,o: Nat,first: FieldWord) -> Eq[
        cell(put(m,At(owner,first.offset),0,first.value),At(owner,o),0),
        first.value if o==first.offset else cell(m,At(owner,o),0)]:
    return rewrite(nat_eq_refl(owner),Refl())


def own_field_result(m: Memory,owner: Nat,words: List[FieldWord],o: Nat) -> Eq[
        cell(written_fields(m,owner,words),At(owner,o),0),
        value_after_fields(words,o,cell(m,At(owner,o),0))]:
    match words:
        case Nil():
            return Refl()
        case Cons(first,rest):
            return trans(own_field_result(put(m,At(owner,first.offset),0,first.value),owner,rest,o),
                cong(lambda before:value_after_fields(rest,o,before),own_field_step(m,owner,o,first)))
