"""Exact object-cell lifecycle cut extracted from source.

The finite states correspond to actual ABI lifecycle words. CAS observes
the actual previous word and atomically changes it only if equal to the
expected word. A stable exact cell and ownership of the same allocation
across transitions are explicit premises; the model does not assert
arbitrary address reuse, concurrent reclamation, or any foreign pointer
is an object cell. The query is the actual LIVE state gate after valid
layout/cache/radix selection; a negative source answer stays unknown.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data

class Cell(Data):pass
@dataclass(frozen=True)
class Free(Cell):pass
@dataclass(frozen=True)
class Reserved(Cell):pass
@dataclass(frozen=True)
class Live(Cell):pass
@dataclass(frozen=True)
class Invalid(Cell):pass

class Outcome(Data):pass

@dataclass(frozen=True)
class Result(Outcome):
    accepted: Bool
    state: Cell

def query_live(exact: Bool,state: Cell)->Bool:
    match state:
        case Live(): return exact
        case _: return False

def publish_cell(observed: Cell)->Outcome:
    match observed:
        case Reserved(): return Result(True,Live())
        case Live(): return Result(True,Live())
        case _: return Result(False,observed)

def retire_cell(initial: Cell,observed: Cell)->Outcome:
    match initial,observed:
        case Free(),_: return Result(True,Free())
        case Reserved(),Reserved(): return Result(True,Free())
        case Reserved(),Free(): return Result(True,Free())
        case Live(),Live(): return Result(True,Free())
        case Live(),Free(): return Result(True,Free())
        case Invalid(),_: return Result(False,initial)
        case _,_: return Result(False,observed)

def retire_live(observed: Cell)->Outcome:
    match observed:
        case Live(): return Result(True,Free())
        case _: return Result(False,observed)
