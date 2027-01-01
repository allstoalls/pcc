"""Exact structural tail counts and a linear bound excluding terminal work."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,linear
from pcc.proof.prelude import Eq,Refl,And,Both
from pcc.proof.private_tail_cost_source import fifo_reads,fifo_releases,fifo_frees,survivor_loads,survivor_releases,private_frees
from pcc.proof.cext_terminal_source import selected_entries,marked_entries
from pcc.proof.cext_terminal import marker_fits


def exact_fifo_reads(n:Nat)->Eq[fifo_reads(n),2*n+1]:
    match n:
        case 0:return Refl()
        case _:return linear(exact_fifo_reads(n-1))


def exact_fifo_releases(n:Nat)->Eq[fifo_releases(n),n]:
    match n:
        case 0:return Refl()
        case _:return linear(exact_fifo_releases(n-1))


def exact_fifo_frees(n:Nat)->Eq[fifo_frees(n),n]:
    match n:
        case 0:return Refl()
        case _:return linear(exact_fifo_frees(n-1))


def exact_survivor_releases(rows:list[Bool])->Eq[survivor_releases(rows),selected_entries(rows)]:
    match rows:
        case []:return Refl()
        case [_,*rest]:return linear(exact_survivor_releases(rest))


def exact_marked_loads(rows:list[Bool])->Eq[survivor_loads(True,rows),1+2*selected_entries(rows)+marked_entries(rows)]:
    match rows:
        case []:return Refl()
        case [mark,*rest]:
            match mark:
                case True:return linear(exact_marked_loads(rest))
                case False:return linear(exact_marked_loads(rest))


def exact_unmarked_loads(rows:list[Bool])->Eq[survivor_loads(False,rows),1+selected_entries(rows)]:
    match rows:
        case []:return Refl()
        case [_,*rest]:return linear(exact_unmarked_loads(rest))


def linear_tail_loads(fifo:Nat,marks:Bool,rows:list[Bool])->Eq[fifo_reads(fifo)+survivor_loads(marks,rows)<=2+2*fifo+3*selected_entries(rows),True]:
    match marks:
        case False:return linear(exact_fifo_reads(fifo),exact_unmarked_loads(rows))
        case True:return linear(exact_fifo_reads(fifo),exact_marked_loads(rows),marker_fits(rows))


def exact_tail_calls(fifo:Nat,rows:list[Bool])->And[
        Eq[fifo_releases(fifo)+survivor_releases(rows),fifo+selected_entries(rows)],
        Eq[fifo_frees(fifo),fifo]]:
    return Both(linear(exact_fifo_releases(fifo),exact_survivor_releases(rows)),exact_fifo_frees(fifo))
