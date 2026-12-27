"""Bind finite physical coverage of the actual masked hash probe."""
import sys
from pcc.proof.extract_allocator_hash_probe import validate_publication, translate as validate_probe, SOURCE, FINGERPRINTS


def translate(allocator=SOURCE):
    validate_probe(allocator)
    return '''"""Source-bound physical successor and finite roster projection.
Actual _granule_find_slot AST: ''' + FINGERPRINTS["_granule_find_slot"] + '''

The actual hash is a machine word; its initial masked home is the input.
Capacity is an admitted positive power of two, with stable valid storage
and nonwrapping index arithmetic. The low-bit projection of mask cap-1
reads exactly the low k bits when cap=2**k. This is the trusted machine
bit interpretation, expanded below as div/mod by two rather than treating
masking as modulo by an arbitrary integer. Occupancy counts every nonzero
key, including the encoded tombstone. The relation between the published
occupancy counter and actual slots, cap admission, concurrency, and the
old-table chain invariant remain separate obligations.
"""
from __future__ import annotations
from pcc.proof.prelude import monus
from pcc.proof.runtime import Nat, Fn, Bool
from pcc.proof.allocator_hash_probe_source import Probe, Hit, Vacancy, Exhausted


def power_two(bits: Nat) -> Nat:
    match bits:
        case 0:
            return 1
        case _:
            return 2*power_two(bits-1)


def low_bits(bits: Nat,value: Nat) -> Nat:
    match bits:
        case 0:
            return 0
        case _:
            return value%2+2*low_bits(bits-1,value//2)


def next_index(bits: Nat,index: Nat) -> Nat:
    return low_bits(bits,index+1)


def physical_index(bits: Nat,home: Nat,steps: Nat) -> Nat:
    match steps:
        case 0:
            return home
        case _:
            return next_index(bits,physical_index(bits,home,steps-1))


def position(cap: Nat,home: Nat,offset: Nat) -> Nat:
    if home+offset<cap:
        return home+offset
    return monus(home+offset,cap)


def distance(cap: Nat,home: Nat,slot: Nat) -> Nat:
    if slot<home:
        return monus(cap,home)+slot
    return monus(slot,home)


def roster_from(bits: Nat,home: Nat,start: Nat,count: Nat) -> list[Nat]:
    match count:
        case 0:
            return []
        case _:
            return [physical_index(bits,home,start),*roster_from(bits,home,start+1,count-1)]


def probe_loads(roster: list[Nat],read: Fn[Nat,Nat],target: Nat) -> Nat:
    match roster:
        case []:
            return 0
        case [index,*rest]:
            if read(index)==0 or read(index)==target:
                return 1
            return 1+probe_loads(rest,read,target)


def completed(result: Probe) -> Bool:
    match result:
        case Exhausted():
            return False
        case _:
            return True


def vacant(result: Probe) -> Bool:
    match result:
        case Vacancy(_):
            return True
        case _:
            return False


def vacancy_is_empty(result: Probe,read: Fn[Nat,Nat]) -> Bool:
    match result:
        case Vacancy(index):
            return read(index)==0
        case _:
            return False


def occupancy(read: Fn[Nat,Nat],n: Nat) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            if read(n-1)==0:
                return occupancy(read,n-1)
            return occupancy(read,n-1)+1


def zero_slot(read: Fn[Nat,Nat],n: Nat) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            if read(n-1)==0:
                return n-1
            return zero_slot(read,n-1)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
